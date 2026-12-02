"""Continuous PCM playback; FFmpeg tempo changes preserve voice pitch."""
import collections
from fractions import Fraction
import logging
import os
import queue
import threading
import wave
from pathlib import Path

import numpy as np
from PySide6.QtCore import QObject, Signal, QTimer
from PySide6.QtMultimedia import QAudioSink, QMediaDevices, QAudioFormat, QAudio


def audio_graph(speed, pitch, rate):
    import av
    graph = av.filter.Graph()
    source = graph.add_abuffer(sample_rate=24000, format="flt", layout="mono", time_base=Fraction(1, 24000))
    previous = source
    ratio = 2 ** (pitch / 12)
    filters = []
    if pitch:
        filters += [("asetrate", str(round(24000 * ratio))), ("aresample", "24000")]
    tempo = speed / ratio
    while tempo < .5 or tempo > 2:
        factor = .5 if tempo < .5 else 2
        filters.append(("atempo", str(factor)))
        tempo /= factor
    if abs(tempo - 1) > .0001:
        filters.append(("atempo", str(tempo)))
    filters.append(("aformat", f"sample_fmts=flt:sample_rates={rate}:channel_layouts=mono"))
    for name, arguments in filters:
        node = graph.add(name, arguments)
        previous.link_to(node)
        previous = node
    sink = graph.add("abuffersink")
    previous.link_to(sink)
    graph.configure()
    return graph, source, sink


class AudioFile:
    """Offline WAV renderer: same speed/pitch filters, no audio device."""
    def __init__(self, path, speed=1, pitch=0):
        if not .5<=speed<=2 or not -6<=pitch<=6:raise ValueError('Недопустимая скорость или тональность экспорта')
        self.path=Path(path)
        self.temporary=self.path.with_suffix('.part')
        self.path.parent.mkdir(parents=True,exist_ok=True)
        self.graph,self.source,self.sink=audio_graph(speed,pitch,24000)
        self.file=wave.open(str(self.temporary),'wb')
        self.file.setparams((1,2,24000,0,'NONE','not compressed'))
        self.pts=0
        self.frames=0

    def drain(self):
        import av
        while True:
            try:frame=self.sink.pull()
            except (av.error.BlockingIOError,av.error.EOFError):break
            samples=frame.to_ndarray().reshape(-1)
            self.file.writeframesraw((np.clip(samples,-1,1)*32767).astype('<i2').tobytes())
            self.frames+=len(samples)

    def append(self,samples,rate):
        import av
        samples=np.asarray(samples,dtype=np.float32).reshape(-1)
        if rate!=24000 or not np.isfinite(samples).all():raise ValueError('Некорректный формат аудио для экспорта')
        if not samples.size:return
        frame=av.AudioFrame.from_ndarray(samples.reshape(1,-1),format='flt',layout='mono')
        frame.sample_rate=24000;frame.time_base=Fraction(1,24000);frame.pts=self.pts
        self.pts+=len(samples);self.source.push(frame);self.drain()

    def finish(self):
        self.source.push(None);self.drain();self.file.close()
        if not self.frames:raise ValueError('Модель не создала аудио')
        os.replace(self.temporary,self.path)
        return str(self.path)

    def close(self):
        self.file.close()
        self.temporary.unlink(missing_ok=True)


class StreamPlayer(QObject):
    started = Signal(object)
    finished = Signal(int)
    processed = Signal(int)
    error = Signal(str)
    output_requested = Signal()
    output_reset = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.session = None
        self.paused = False
        self.speed = 1.0
        self.pitch = 0
        self.volume = .8
        self.jobs = queue.Queue()
        self.buffers = collections.deque()
        self.condition = threading.Condition()
        self.finished_session = None
        self.queued_samples = 0
        self.alive = True
        self.rate = 44100
        self.stream = None
        self.device_id = None
        self.output_name = ""
        self.output_error = None
        self.pending_output = b""
        self.media_devices = QMediaDevices(self)
        self.media_devices.audioOutputsChanged.connect(self.ensure_output)
        self.output_requested.connect(self.ensure_output)
        self.output_reset.connect(self.close_output)
        self.output_timer = QTimer(self)
        self.output_timer.setInterval(10)
        self.output_timer.timeout.connect(self.pump_output)
        self.offset = 0
        self.silence = 0
        self.thread = threading.Thread(target=self.run, daemon=True)
        self.thread.start()

    def start(self, identity):
        self.stop()
        with self.condition:
            self.session = identity
            self.paused = False

    def enqueue(self, event):
        self.jobs.put(("audio", event))

    def finish(self, identity):
        self.jobs.put(("done", {"id": identity}))

    def stop(self):
        with self.condition:
            self.session = None
            self.finished_session = None
            self.buffers.clear()
            self.queued_samples = 0
            self.offset = 0
            self.silence = 0
            self.paused = False
            self.condition.notify_all()
        self.output_reset.emit()

    def pause(self):
        with self.condition:
            self.paused = True

    def resume(self):
        with self.condition:
            self.paused = False

    def set_speed(self, value):
        self.speed = value

    def set_volume(self, value):
        self.volume = value

    def set_pitch(self, value):
        self.pitch = value

    def callback(self, outdata, frames, time_info, status):
        outdata.fill(0)
        notices = []
        completed = None
        with self.condition:
            if self.paused:
                return
            written = 0
            while written < frames and self.buffers:
                samples, event = self.buffers[0]
                if self.offset == 0:
                    notices.append(event)
                amount = min(frames - written, len(samples) - self.offset)
                outdata[written:written + amount, 0] = samples[self.offset:self.offset + amount] * self.volume
                self.offset += amount
                written += amount
                self.queued_samples -= amount
                if self.offset == len(samples):
                    self.buffers.popleft()
                    self.offset = 0
            if written:
                self.silence = 0
            elif self.finished_session == self.session and self.session is not None:
                self.silence += frames
                if self.silence >= self.rate * .2:
                    completed = self.session
                    self.finished_session = None
            self.condition.notify_all()
        for event in notices:
            self.started.emit(event)
        if completed is not None:
            self.finished.emit(completed)

    def open_stream(self):
        # The worker requests creation on the Qt thread, where device notifications live.
        self.output_error = None
        identity = self.session
        self.output_requested.emit()
        with self.condition:
            while self.alive and identity == self.session and self.stream is None and self.output_error is None:
                self.condition.wait(.1)
        if identity != self.session:
            raise InterruptedError("Воспроизведение отменено")
        if self.output_error:
            raise RuntimeError(self.output_error)

    def ensure_output(self):
        if self.session is None and self.stream is None:
            return
        device = QMediaDevices.defaultAudioOutput()
        if not device.isNull() and self.stream is not None and bytes(device.id()) == self.device_id:
            return
        self.close_output()
        try:
            if device.isNull():
                raise RuntimeError("В Windows нет доступного устройства вывода звука по умолчанию.")
            import av
            fmt = device.preferredFormat()
            self.output_format = fmt
            self.resampler = av.AudioResampler(format="flt", layout="mono", rate=fmt.sampleRate())
            self.output_pts = 0
            sink = QAudioSink(device, fmt, self)
            sink.setBufferSize(max(256, fmt.sampleRate() * fmt.bytesPerFrame() // 20))
            self.output_io = sink.start()
            if self.output_io is None or sink.error() != QAudio.Error.NoError:
                sink.stop()
                sink.deleteLater()
                raise RuntimeError("Не удалось открыть системное устройство вывода звука.")
            self.stream = sink
            self.device_id = bytes(device.id())
            self.output_name = device.description()
            self.output_error = None
            logging.info("Audio output follows Windows default: %s (%s)", self.output_name, self.device_id)
            self.output_timer.start()
        except Exception as exc:
            self.output_error = str(exc)
            self.error.emit(str(exc))
        finally:
            with self.condition:
                self.condition.notify_all()

    def close_output(self):
        self.output_timer.stop()
        if self.stream is not None:
            self.stream.stop()
            self.stream.deleteLater()
            self.stream = None
        self.pending_output = b""
        self.device_id = None

    def pump_output(self):
        # Qt resolves the current endpoint ID, independently of PortAudio's startup cache.
        self.ensure_output()
        if self.stream is None:
            return
        import av
        try:
            if self.stream.error() in (QAudio.Error.OpenError, QAudio.Error.IOError, QAudio.Error.FatalError):
                raise RuntimeError("Системное аудиоустройство отключено или недоступно.")
            for _ in range(12):
                if self.stream is None:
                    return
                available = self.stream.bytesFree()
                if available <= 0:
                    break
                if not self.pending_output:
                    fmt = self.output_format
                    frames = min(441, int(available / fmt.bytesPerFrame() * self.rate / fmt.sampleRate()) - 16)
                    if frames <= 0:
                        break
                    data = np.zeros((frames, 1), dtype=np.float32)
                    current_sink, current_session = self.stream, self.session
                    self.callback(data, frames, None, None)
                    # Completion may synchronously stop the sink and start the next queued session.
                    if self.stream is not current_sink or self.session != current_session:
                        return
                    frame = av.AudioFrame.from_ndarray(data.T.copy(), format="flt", layout="mono")
                    frame.sample_rate = self.rate
                    frame.time_base = Fraction(1, self.rate)
                    frame.pts = self.output_pts
                    self.output_pts += frames
                    blocks = self.resampler.resample(frame)
                    if not blocks:
                        continue
                    samples = np.concatenate([b.to_ndarray().reshape(-1) for b in blocks])
                    samples = np.repeat(samples[:, None], fmt.channelCount(), axis=1)
                    if fmt.sampleFormat() == QAudioFormat.SampleFormat.Float:
                        pcm = samples.astype("<f4")
                    elif fmt.sampleFormat() == QAudioFormat.SampleFormat.Int16:
                        pcm = (np.clip(samples, -1, 1) * 32767).astype("<i2")
                    elif fmt.sampleFormat() == QAudioFormat.SampleFormat.Int32:
                        pcm = (np.clip(samples, -1, 1) * 2147483647).astype("<i4")
                    elif fmt.sampleFormat() == QAudioFormat.SampleFormat.UInt8:
                        pcm = ((np.clip(samples, -1, 1) + 1) * 127.5).astype("uint8")
                    else:
                        raise RuntimeError("Неподдерживаемый формат системного аудиоустройства.")
                    self.pending_output = pcm.tobytes()
                written = self.output_io.write(self.pending_output[:available])
                if written < 0:
                    raise RuntimeError("Системное аудиоустройство отключено или недоступно.")
                if written == 0:
                    break
                self.pending_output = self.pending_output[written:]
        except Exception as exc:
            self.close_output()
            self.error.emit(str(exc))

    def append(self, samples, event):
        if not len(samples):
            return
        with self.condition:
            # Limit prepared audio to 20 seconds; synthesis is backpressured by acknowledgments.
            while self.alive and event["id"] == self.session and self.queued_samples > self.rate * 20:
                self.condition.wait(.1)
            if event["id"] == self.session:
                self.buffers.append((samples.copy(), event))
                self.queued_samples += len(samples)

    def run(self):
        import av
        graph = None
        source = sink = None
        session = None
        speed = None
        pitch = None
        last_event = None
        pts = 0

        def drain(event):
            while True:
                try:
                    frame = sink.pull()
                except (av.error.BlockingIOError, av.error.EOFError):
                    return
                self.append(frame.to_ndarray().reshape(-1), event)

        while self.alive:
            try:
                kind, event = self.jobs.get(timeout=.1)
            except queue.Empty:
                continue
            path = Path(event["path"]) if kind == "audio" else None
            try:
                if event["id"] != self.session:
                    continue
                if kind == "done":
                    if graph is not None and session == event["id"]:
                        source.push(None)
                        drain(last_event)
                        graph = None
                    with self.condition:
                        if event["id"] == self.session:
                            self.finished_session = event["id"]
                    continue
                if self.stream is None:
                    self.open_stream()
                if session != event["id"] or speed != self.speed or pitch != self.pitch or graph is None:
                    if graph is not None and session == event["id"]:
                        source.push(None)
                        drain(last_event)
                    session, speed, pitch = event["id"], self.speed, self.pitch
                    graph, source, sink = audio_graph(speed, pitch, self.rate)
                    pts = 0
                with wave.open(str(path), "rb") as file:
                    if file.getnchannels() != 1 or file.getsampwidth() != 2 or file.getframerate() != 24000:
                        raise ValueError("Неподдерживаемый формат звука от модели")
                    samples = np.frombuffer(file.readframes(file.getnframes()), dtype="<i2").astype(np.float32) / 32768
                frame = av.AudioFrame.from_ndarray(samples.reshape(1, -1), format="flt", layout="mono")
                frame.sample_rate = 24000
                frame.time_base = Fraction(1, 24000)
                frame.pts = pts
                pts += len(samples)
                source.push(frame)
                last_event = event
                drain(event)
                self.processed.emit(event["id"])
            except Exception as exc:
                logging.exception("Playback failed")
                if event["id"] == self.session:
                    self.error.emit(str(exc))
                graph = None
            finally:
                if path:
                    try:
                        path.unlink(missing_ok=True)
                    except OSError:
                        logging.warning("Unable to remove temporary audio: %s", path)

    def close(self):
        self.stop()
        self.alive = False
        self.thread.join(timeout=2)
        self.close_output()
