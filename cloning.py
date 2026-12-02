"""Local reference audio, microphone capture and voice-creation dialog."""
import gc
import os
import shutil
import time
import textwrap
import uuid
from pathlib import Path

import numpy as np
from PySide6.QtCore import QTimer, Qt
from PySide6.QtWidgets import (QDialog, QDoubleSpinBox, QFileDialog, QFormLayout,
    QHBoxLayout, QLabel, QLineEdit, QPlainTextEdit, QPushButton, QVBoxLayout, QWidget, QStackedWidget, QTabWidget, QCheckBox, QProgressBar)
from core import CATALOG, DATA, MODELS, ROOT, atomic_json, clone_folder, clone_profile, installed

from ui_controls import FieldComboBox
from localization import translate as tr

READING_SCRIPTS = {
    "Русский": "Утром Юлия открыла окно. Тёплый ветер шевелил ветви, а во дворе спокойно разговаривали люди. Я читаю ровно, своим обычным голосом.",
    "Русский + English": "Сегодня мы спокойно читаем текст и сохраняем естественный тембр. This is my normal speaking voice, with clear words and a steady rhythm.",
    "Русский · мягкие и твёрдые звуки": "У двери лежал плед, а на полке стояли книги. Лена взяла тёплый чай, медленно села рядом и продолжила спокойный разговор.",
    "Русский · шипящие и звонкие": "Свежий ветер шевелит листья. За окном жужжит шмель, щебечут птицы, а вдоль дорожки цветёт жасмин. Я произношу слова ясно, без спешки.",
    "Русский · вопросы и завершения": "Мы уже закончили работу. Когда начинается следующая встреча? Завтра, после обеда. Хорошо, я запишу время и спокойно продолжу чтение.",
    "Русский · числа и перечисление": "Сегодня второе октября. Встреча начнётся в половине третьего. На столе лежат три книги, пять листов бумаги и маленький синий карандаш.",
    "English · connected speech": "The morning air feels fresh and warm. I speak clearly at a comfortable pace, keeping the same natural voice from beginning to end.",
    "English · consonants and vowels": "A thoughtful friend brought three yellow flowers. We walked through the quiet garden, shared a cheerful story, and watched the birds fly home.",
    "Смешанный · технические слова": "Открой GitHub и проверь новый workflow. The update is ready for review. Теперь можно сохранить файл и продолжить работу обычным голосом."}

SCRIPT_NOTES = {
    "Русский":"Базовый ровный эталон: гласные, естественные переходы между словами и спокойные завершения фраз.",
    "Русский + English":"Два языка одним тембром. Читайте английскую часть естественно; не имитируйте другой голос.",
    "Русский · мягкие и твёрдые звуки":"Разные мягкие/твёрдые согласные и сочетания с гласными в обычных словах.",
    "Русский · шипящие и звонкие":"Ш, ж, щ, ч, с, з и сочетания согласных. Читайте как обычный рассказ, не как скороговорку.",
    "Русский · вопросы и завершения":"Спокойное утверждение, вопрос и ответ. Не повышайте эмоциональность и не меняйте тембр.",
    "Русский · числа и перечисление":"Размеренный ритм, числа и перечисление. Числа написаны словами, чтобы расшифровка была однозначной.",
    "English · connected speech":"Связная английская речь, плавные переходы и естественный ритм. Подходит, если вы свободно говорите по-английски.",
    "English · consonants and vowels":"Английские th, w, r, f, voiced/unvoiced consonants и разные гласные в связной речи.",
    "Смешанный · технические слова":"Переключение русского и английского с GitHub/workflow без смены диктора. Расшифруйте эти слова так же, как прочли."}


def clean_reference(samples):
    samples = np.asarray(samples, dtype=np.float32).reshape(-1)
    if not 2.9 * 24000 <= len(samples) <= 15 * 24000 or not np.isfinite(samples).all():
        raise ValueError("Выберите от 3 до 15 секунд речи одного человека.")
    samples = samples - np.mean(samples)
    peak = float(np.max(np.abs(samples)))
    rms = float(np.sqrt(np.mean(samples ** 2)))
    if rms < .0001 or peak < .001:
        raise ValueError("Образец слишком тихий или содержит тишину. Запишите речь ещё раз.")
    clipping = float(np.mean(np.abs(samples) >= .995))
    width = 480
    energy = np.sqrt(np.mean(samples[:len(samples) // width * width].reshape(-1, width) ** 2, axis=1))
    active = np.flatnonzero(energy > max(.0001, peak * .012))
    if not len(active):
        raise ValueError("В образце не найден достаточно громкий голос.")
    samples = samples[max(0, int(active[0]) * width - 2880):min(len(samples), (int(active[-1]) + 1) * width + 2880)]
    if len(samples) < 2.5 * 24000:
        raise ValueError("После удаления тишины осталось мало речи. Нужен более длинный образец.")
    samples *= min(.1 / np.sqrt(np.mean(samples ** 2)), .95 / np.max(np.abs(samples)))
    return samples, dict(duration=round(len(samples) / 24000, 2), clipping=round(clipping, 4))


def import_reference(source, destination, start=0, duration=12):
    import av
    import soundfile as sf
    source = Path(source)
    if not source.is_file() or source.stat().st_size > 500 * 1024**2 or not 0 <= start <= 3600 or not 3 <= duration <= 15:
        raise ValueError("Выберите локальный аудиофайл до 500 МБ и фрагмент 3–15 секунд.")
    pieces = []
    with av.open(str(source)) as container:
        if not container.streams.audio:
            raise ValueError("В файле нет аудиодорожки.")
        if start:
            try:
                container.seek(int(max(0, start - 1) * av.time_base))
            except av.error.FFmpegError:
                pass
        resampler = av.AudioResampler(format="flt", layout="mono", rate=24000)
        position = 0.0
        for frame in container.decode(audio=0):
            for converted in resampler.resample(frame):
                samples = converted.to_ndarray().reshape(-1)
                stamp = float(converted.time) if converted.time is not None else position
                a = max(0, round((start - stamp) * 24000))
                b = min(len(samples), round((start + duration - stamp) * 24000))
                if b > a:
                    pieces.append(samples[a:b])
                position = stamp + len(samples) / 24000
            if position >= start + duration:
                break
        for converted in resampler.resample(None):
            stamp = float(converted.time) if converted.time is not None else position
            samples = converted.to_ndarray().reshape(-1)
            a, b = max(0, round((start - stamp) * 24000)), min(len(samples), round((start + duration - stamp) * 24000))
            if b > a:
                pieces.append(samples[a:b])
    if not pieces:
        raise ValueError("Выбранный участок находится за пределами файла.")
    samples, info = clean_reference(np.concatenate(pieces)[:round(duration * 24000)])
    Path(destination).parent.mkdir(parents=True, exist_ok=True)
    sf.write(str(destination), samples, 24000, subtype="PCM_16")
    return info


def transcribe_reference(path, task):
    if not installed("asr"):
        raise ValueError("Распознавание записи отключено. Впишите точный текст образца вручную.")
    dlls = ROOT / "runtime" / "Lib" / "site-packages" / "torch" / "lib"
    os.environ["PATH"] = str(dlls) + os.pathsep + os.environ.get("PATH", "")
    handle = os.add_dll_directory(str(dlls))
    from faster_whisper import WhisperModel
    model = None
    try:
        task.signals.progress.emit(0, "Распознаю локально на GPU…")
        try:
            model = WhisperModel(str(MODELS / "asr"), device="cuda", compute_type="float16", local_files_only=True)
        except RuntimeError:
            task.signals.progress.emit(0, "GPU распознавания недоступен. Использую CPU…")
            model = WhisperModel(str(MODELS / "asr"), device="cpu", compute_type="int8", local_files_only=True, cpu_threads=4)
        parts, _ = model.transcribe(str(path), beam_size=5, temperature=0, vad_filter=True, condition_on_previous_text=False)
        text = []
        for part in parts:
            if task.cancel.is_set():
                raise InterruptedError("Распознавание отменено")
            text.append(part.text.strip())
        if not text:
            raise ValueError("Речь не распознана. Запишите чистый образец или впишите его текст.")
        return " ".join(text)
    finally:
        del model
        gc.collect()
        handle.close()


class VoiceDialog(QDialog):
    def __init__(self, window):
        super().__init__(window)
        self.window = window
        self.identity = uuid.uuid4().hex
        self.folder = clone_folder(self.identity)
        self.folder.mkdir(parents=True)
        self.source = None
        self.info = None
        self.stream = None
        self.blocks = []
        self.count = 0
        self.busy = False
        self.closed = False
        self.task = None
        self.setWindowTitle(tr("Новый голос"))
        self.resize(700, 680)
        self.setMinimumSize(600, 560)
        layout = QVBoxLayout(self)
        self.stage_title = QLabel(tr("1. Голосовой образец"))
        self.stage_title.setObjectName("section")
        layout.addWidget(self.stage_title)
        hint = QLabel(tr("Чистая речь одного человека, без музыки и эха. Всё обрабатывается локально."))
        hint.setWordWrap(True)
        layout.addWidget(hint)
        self.pages = QStackedWidget()
        layout.addWidget(self.pages, 1)
        sample_page, prepare_page = QWidget(), QWidget()
        sample_layout, prepare_layout = QVBoxLayout(sample_page), QVBoxLayout(prepare_page)
        self.pages.addWidget(sample_page)
        self.pages.addWidget(prepare_page)
        self.source_tabs = QTabWidget()
        sample_layout.addWidget(self.source_tabs, 1)
        file_page, mic_page = QWidget(), QWidget()
        file_layout, mic_layout = QVBoxLayout(file_page), QVBoxLayout(mic_page)
        self.source_tabs.addTab(file_page, tr("Аудиофайл"))
        self.source_tabs.addTab(mic_page, tr("Микрофон"))
        form = QFormLayout()
        self.name = QLineEdit()
        self.name.setMaxLength(60)
        form.addRow(tr("Название голоса"), self.name)
        self.engine = FieldComboBox()
        self.engine.addItem(tr("Qwen Base 1.7B · качество + быстрый поток"), "qwen-base")
        for key,value in CATALOG.items():
            if value.get("clone"):
                self.engine.addItem(tr(value["name"]),key)
        form.addRow(tr("Движок клонирования"), self.engine)
        self.mic = FieldComboBox()
        try:
            import sounddevice as sd
            for index, device in enumerate(sd.query_devices()):
                if device["max_input_channels"]:
                    self.mic.addItem(tr(device["name"]), index)
            self.mic.setCurrentIndex(max(0, self.mic.findData(sd.default.device[0])))
        except Exception:
            pass
        mic_form = QFormLayout()
        mic_form.addRow(tr("Микрофон"), self.mic)
        mic_layout.addLayout(mic_form)
        self.start = QDoubleSpinBox()
        self.start.setRange(0, 3600)
        self.start.setSuffix(tr(" с"))
        file_form = QFormLayout()
        file_form.addRow(tr("Начало участка"), self.start)
        file_layout.addLayout(file_form)
        self.duration = QDoubleSpinBox()
        self.duration.setRange(3, 15)
        self.duration.setValue(15)
        self.duration.setSuffix(tr(" с"))
        duration_form = QFormLayout()
        duration_form.addRow(tr("Длина образца"), self.duration)
        sample_layout.addLayout(duration_form)
        for title, widget in (("Название голоса", self.name), ("Движок клонирования", self.engine), ("Микрофон", self.mic), ("Начало участка", self.start), ("Длина образца", self.duration)):
            widget.setAccessibleName(tr(title))
        prepare_layout.addLayout(form)
        self.fast_start = QCheckBox(tr("Быстрый старт: загружать этот голос при запуске приложения"))
        self.fast_start.setChecked(True)
        self.fast_start.setToolTip(tr("Заранее прогревает движок, чтобы горячая клавиша быстро запускала речь. Таймер выгрузки в настройках остаётся действующим; после выгрузки потребуется холодная загрузка."))
        prepare_layout.addWidget(self.fast_start)
        row = QHBoxLayout()
        self.file_button = QPushButton(tr("Загрузить аудио"))
        self.file_button.clicked.connect(self.choose_file)
        self.record_button = QPushButton(tr("Записать с микрофона"))
        self.record_button.clicked.connect(self.record)
        self.extract_button = QPushButton(tr("Взять выбранный участок"))
        self.extract_button.clicked.connect(self.extract)
        for widget in (self.file_button, self.extract_button):
            row.addWidget(widget)
        file_layout.addLayout(row)
        file_layout.addWidget(QLabel(tr("WAV, MP3, FLAC и другие аудиоформаты.\nИз длинного файла можно выбрать участок 3–15 секунд.")))
        file_layout.addStretch()
        self.status = QLabel(tr("Загрузите аудио или запишите свой голос."))
        self.status.setWordWrap(True)
        layout.addWidget(self.status)
        self.progress = QProgressBar()
        self.progress.setRange(0, 0)
        self.progress.setAccessibleName(tr("Обработка голосового образца"))
        layout.addWidget(self.progress)
        self.script_choice = FieldComboBox()
        for title in READING_SCRIPTS:
            self.script_choice.addItem(tr(title), title)
        self.script_choice.setAccessibleName(tr("Язык текста для записи"))
        self.script_choice.setToolTip(tr("Для русско-английского чтения можно записать образец с обоими языками. Читайте своим обычным голосом, без намеренного изменения тембра."))
        mic_layout.addWidget(QLabel(tr("Можно прочитать этот текст обычным голосом:")))
        mic_layout.addWidget(self.script_choice)
        self.script_text = QLabel(READING_SCRIPTS[self.script_choice.currentData()])
        self.script_text.setProperty("verbatim", True)
        self.script_text.setWordWrap(True)
        self.script_text.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        mic_layout.addWidget(self.script_text)
        self.script_note=QLabel(tr(SCRIPT_NOTES[self.script_choice.currentData()]))
        self.script_note.setWordWrap(True)
        mic_layout.addWidget(self.script_note)
        recording_hint=QLabel(tr("Один голос, тот же микрофон и расстояние. Без музыки, шёпота и нарочитых эмоций. Эти тексты расширяют разнообразие звуков, но не гарантируют улучшение каждой модели."))
        recording_hint.setWordWrap(True)
        mic_layout.addWidget(recording_hint)
        mic_layout.addWidget(self.record_button)
        mic_layout.addWidget(QLabel(tr("Говорите в обычном темпе. Остановите запись, когда закончите.\nДля хорошего эталона обычно достаточно 8–12 секунд.")))
        mic_layout.addStretch()
        self.script_choice.currentIndexChanged.connect(lambda: self.script_text.setText(READING_SCRIPTS[self.script_choice.currentData()]))
        self.script_choice.currentIndexChanged.connect(lambda:self.script_note.setText(tr(SCRIPT_NOTES[self.script_choice.currentData()])))
        row = QHBoxLayout()
        self.listen_button = QPushButton(tr("Прослушать образец"))
        self.listen_button.clicked.connect(lambda: self.window.listen_reference(self.folder / "reference.wav"))
        self.asr_button = QPushButton(tr("Распознать текст образца"))
        self.asr_button.clicked.connect(self.transcribe)
        row.addWidget(self.listen_button)
        self.asr_button.hide()
        prepare_layout.addLayout(row)
        self.script_button = QPushButton(tr("Я прочитал текст подсказки — вставить его"))
        self.script_button.setToolTip(tr("Вставляет подсказку в расшифровку. Убедитесь, что вы произнесли её полностью и что в выбранном участке нет лишних слов."))
        self.script_button.clicked.connect(lambda: self.transcript.setPlainText(self.script_text.text()))
        prepare_layout.addWidget(self.script_button)
        prepare_layout.addWidget(QLabel(tr("Точный текст образца — исправьте ошибки распознавания:")))
        self.transcript = QPlainTextEdit()
        self.transcript.setAccessibleName(tr("Текст голосового образца"))
        self.transcript.setPlaceholderText(tr("Впишите только слова, произнесённые в выбранном участке. Это важно для качества клонирования."))
        prepare_layout.addWidget(self.transcript, 1)
        row = QHBoxLayout()
        self.back_button = QPushButton(tr("Назад"))
        self.back_button.clicked.connect(lambda: self.set_stage(0))
        row.addWidget(self.back_button)
        self.next_button = QPushButton(tr("Далее"))
        self.next_button.setObjectName("primary")
        self.next_button.clicked.connect(lambda: self.set_stage(1))
        row.addWidget(self.next_button)
        self.prepare_button = QPushButton(tr("Подготовить и сохранить голос"))
        self.prepare_button.setObjectName("primary")
        self.prepare_button.clicked.connect(self.prepare)
        row.addWidget(self.prepare_button)
        cancel = QPushButton(tr("Отмена"))
        cancel.clicked.connect(self.reject)
        row.addWidget(cancel)
        layout.addLayout(row)
        for widget in self.findChildren(QLabel):
            widget.setTextFormat(Qt.TextFormat.PlainText)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.record_tick)
        for widget, text in ((self.duration, "Длина эталона: 3–15 секунд. Рекомендуется 8–12 секунд чистой речи; длиннее не всегда лучше для клонирования."),
            (self.start, "Начальная позиция участка в загруженном аудиофайле. После изменения нажмите «Взять выбранный участок»."),
            (self.engine, "Qwen выдаёт звук потоком и лучше подходит для горячей клавиши. OmniVoice готовит целую фразу до воспроизведения; может стартовать медленнее."),
            (self.asr_button, "Whisper large-v3 локально распознаёт слова образца. Скачайте модель в каталоге. Исправьте ошибки перед подготовкой голоса."),
            (self.prepare_button, "Сохраняет ваш образец и заранее кодирует голос. Текущее чтение остановится. После подготовки анализ не повторяется при каждой горячей клавише."),
            (self.listen_button, "Прослушивает только выбранный участок. Заменяет текущее чтение."),
            (self.record_button, "Запись начинается только после нажатия. Остановите её вручную или дождитесь выбранной длины."),
            (self.transcript, "Текст должен точно совпадать со словами в образце. Неточный текст ухудшает клонирование и может попасть в озвучку.")):
            widget.setToolTip(tr(text))
        for widget, text in ((self.name, "Имя, под которым голос появится в вашей локальной библиотеке."),
            (self.mic, "Выберите микрофон, с которого хотите записать образец."),
            (self.file_button, "Загружает аудио. Исходный файл не изменяется; выбранный участок сохраняется в папке приложения."),
            (self.extract_button, "Обновляет образец после изменения начальной позиции или длины."),
            (self.next_button, "Перейти к точному тексту образца и подготовке голосовых признаков."),
            (self.back_button, "Вернуться к записи или выбору другого участка.")):
            widget.setToolTip(tr(text))
        self.refresh()
        for control in self.findChildren(QWidget):
            if control.toolTip():
                control.setToolTip(tr(textwrap.fill(control.toolTip(), width=68)))
        if not self.mic.count():
            self.status.setText(tr("Микрофон не найден. Можно загрузить аудиофайл."))

    def set_stage(self, stage):
        self.pages.setCurrentIndex(stage)
        self.stage_title.setText(tr("1. Голосовой образец" if stage == 0 else "2. Текст и подготовка голоса"))
        if self.info and not self.busy:
            self.status.setText(tr("Прослушайте образец и проверьте его точный текст." if stage else "Образец готов. Нажмите «Далее»."))
        self.refresh()

    def refresh(self):
        self.progress.setVisible(self.busy and self.stream is None)
        for widget in (self.name, self.engine, self.mic, self.start, self.duration, self.file_button, self.transcript, self.fast_start):
            widget.setEnabled(not self.busy)
        self.record_button.setEnabled(self.stream is not None or (not self.busy and self.mic.count() > 0))
        self.extract_button.setEnabled(not self.busy and self.source is not None)
        for widget in (self.listen_button, self.asr_button, self.prepare_button):
            widget.setEnabled(not self.busy and self.info is not None)
        self.script_button.setEnabled(not self.busy and self.info is not None)
        if getattr(self,"append_identity",None):
            self.engine.setEnabled(False)
            self.name.setReadOnly(True)
        self.script_button.setVisible(self.source_tabs.currentIndex() == 1)
        self.script_choice.setEnabled(not self.busy)
        self.source_tabs.tabBar().setEnabled(not self.busy)
        self.back_button.setVisible(self.pages.currentIndex() == 1)
        self.back_button.setEnabled(not self.busy)
        self.next_button.setVisible(self.pages.currentIndex() == 0)
        self.next_button.setEnabled(not self.busy and self.info is not None)
        self.prepare_button.setVisible(self.pages.currentIndex() == 1)
        self.next_button.setDefault(self.pages.currentIndex() == 0)
        self.prepare_button.setDefault(self.pages.currentIndex() == 1)

    def choose_file(self):
        path, _ = QFileDialog.getOpenFileName(self, tr("Выберите голосовой образец"), "", tr("Аудио (*.wav *.mp3 *.flac *.ogg *.m4a *.aac *.wma *.mp4);;Все файлы (*)"))
        if path:
            self.source = Path(path)
            if not self.name.text():
                self.name.setText(self.source.stem[:80])
            self.extract()

    def extract(self):
        if self.source is None:
            return
        self.info = None
        self.transcript.clear()
        source, start, duration = self.source, self.start.value(), self.duration.value()
        self.run_task(lambda task: import_reference(source, self.folder / "reference.wav", start, duration), self.sample_ready)

    def sample_ready(self, info):
        self.info = info
        warning = " Есть перегрузка записи: лучше записать заново." if info["clipping"] > .01 else ""
        self.status.setText(tr(f'Образец: {info["duration"]} с. Нажмите «Далее», чтобы прослушать и проверить текст.' + warning))
        self.refresh()

    def run_task(self, function, complete):
        self.busy = True
        self.status.setText(tr("Обрабатываю образец…"))
        self.refresh()
        def result(value):
            self.busy = False
            if not self.closed:
                complete(value)
                self.refresh()
            else:
                self.cleanup()
        def error(message):
            self.busy = False
            if not self.closed:
                self.status.setText(tr(message))
                self.refresh()
            else:
                self.cleanup()
        self.task = self.window.background(function, result, error,
            lambda percent, text: self.status.setText(tr(text)) if not self.closed else None)

    def transcribe(self):
        self.run_task(lambda task: transcribe_reference(self.folder / "reference.wav", task),
            lambda text: (self.transcript.setPlainText(text), self.status.setText(tr("Текст распознан. Проверьте его перед подготовкой голоса."))))

    def record(self):
        if self.stream:
            self.stop_recording()
            return
        try:
            self.window.stop(advance=False)
            import sounddevice as sd
            device = self.mic.currentData()
            self.rate = int(sd.query_devices(device)["default_samplerate"])
            self.blocks, self.count = [], 0
            self.record_issue = ""
            self.record_limit = round(self.duration.value() * self.rate)
            def callback(data, frames, timing, status):
                if status:
                    self.record_issue = str(status)
                amount = min(frames, self.record_limit - self.count)
                if amount > 0:
                    self.blocks.append(data[:amount, 0].copy())
                    self.count += amount
            self.stream = sd.InputStream(device=device, samplerate=self.rate, channels=1, dtype="float32", callback=callback)
            self.stream.start()
            self.busy = True
            self.info = None
            self.transcript.clear()
            self.record_button.setText(tr("Остановить запись"))
            self.timer.start(100)
            self.refresh()
        except Exception as exc:
            if self.stream:
                self.stream.close()
            self.stream = None
            self.status.setText(tr("Не удалось открыть микрофон: " + str(exc)))

    def record_tick(self):
        if self.stream and not self.stream.active:
            self.record_issue = "Микрофон перестал передавать звук"
            self.blocks = []
            self.stop_recording()
            self.status.setText(tr(self.record_issue + ". Повторите запись."))
            return
        self.status.setText(tr(f"Записываю: {self.count / self.rate:.1f} с / {self.record_limit / self.rate:.0f} с"))
        if self.count >= self.record_limit:
            self.stop_recording()

    def stop_recording(self):
        self.timer.stop()
        if self.stream:
            try:
                self.stream.stop()
            except Exception as exc:
                self.record_issue = str(exc)
            finally:
                self.stream.close()
            self.stream = None
        self.busy = False
        self.record_button.setText(tr("Записать с микрофона"))
        if getattr(self, "record_issue", ""):
            self.blocks = []
            self.status.setText(tr("В записи были пропуски звука. Повторите запись."))
        if not self.closed and self.blocks:
            import soundfile as sf
            source = self.folder / "recording.wav"
            sf.write(str(source), np.concatenate(self.blocks), self.rate)
            self.blocks = []
            self.source = source
            self.start.setValue(0)
            self.extract()
        self.refresh()

    def prepare(self):
        if self.closed:
            return
        if self.info is None:
            self.status.setText(tr("Сначала добавьте голосовой образец."))
            return
        name, text = self.name.text().strip(), self.transcript.toPlainText().strip()
        if not name or not text or len(text) > min(1200, self.info["duration"] * 50):
            self.status.setText(tr("Укажите название и точный текст только этого образца, без лишних слов."))
            return
        engines = ("qwen-base", "omni") if self.engine.currentData() == "both" else (self.engine.currentData(),)
        if self.engine.currentData() == "all":
            engines=tuple(key for key,value in CATALOG.items() if (key in ("qwen-base","omni") or value.get("clone")) and installed(key))
            if getattr(self,"edit_identity",None):
                engines=tuple(dict.fromkeys((*engines,clone_profile(self.edit_identity)["engine"])))
        if not engines:
            self.status.setText(tr("Сначала скачайте движок клонирования."))
            return
        if getattr(self,"edit_identity",None):
            old = clone_profile(self.edit_identity)
            if not getattr(self,"append_identity",None) and engines == (old["engine"],) and old["transcript"] == text and (clone_folder(self.edit_identity)/"reference.wav").read_bytes() == (self.folder/"reference.wav").read_bytes():
                old.update(name=name + " · " + ("Qwen" if engines[0]=="qwen-base" else CATALOG[engines[0]].get("tag",CATALOG[engines[0]]["name"])),base_name=name)
                atomic_json(clone_folder(self.edit_identity)/"profile.json",old)
                self.cleanup()
                self.closed = True
                self.window.refresh_clones()
                self.window.refresh_summary()
                self.accept()
                return
        if not all(installed(engine) for engine in engines):
            self.status.setText(tr("Сначала скачайте выбранный движок в каталоге моделей."))
            return
        addition=None
        if getattr(self,"append_identity",None):
            old=clone_profile(self.append_identity)
            if old["engine"] not in ("qwen-base","xtts2") or engines!=(old["engine"],) or len(old.get("samples",[]))>=7:
                self.status.setText(tr("Уточнение доступно для Qwen Base и XTTS, до восьми образцов на голос."))
                return
            if self.info.get("clipping",0)>.005:
                self.status.setText(tr("Новая запись перегружена. Уменьшите усиление микрофона и запишите ещё раз."))
                return
            addition=dict(file=f'sample-{len(old.get("samples",[]))+1:02}.wav',text=text,duration=self.info["duration"])
            original=clone_folder(self.append_identity)
            if any((self.folder/"reference.wav").read_bytes()==(original/file).read_bytes() for file in ["reference.wav",*[s["file"] for s in old.get("samples",[])]]):
                self.status.setText(tr("Эта запись уже есть в голосе. Прочитайте другой текст или выберите новый участок."))
                return
            shutil.copy2(self.folder/"reference.wav",self.folder/"addition.wav")
            shutil.copy2(self.folder/"addition.wav",self.folder/addition["file"])
            shutil.copy2(clone_folder(self.append_identity)/"reference.wav",self.folder/"reference.wav")
            for sample in old.get("samples",[]):shutil.copy2(clone_folder(self.append_identity)/sample["file"],self.folder/sample["file"])
        for identity,engine in getattr(self,"variants",[]):
            if identity != self.identity:
                folder=clone_folder(identity)
                try:
                    if folder.exists():shutil.rmtree(folder)
                except OSError:
                    self.status.setText(tr("Не удалось очистить предыдущую попытку. Закройте диалог и повторите подготовку."))
                    return
        self.variants = []
        for index, engine in enumerate(engines):
            identity = self.identity if index == 0 else uuid.uuid4().hex
            folder = clone_folder(identity)
            folder.mkdir(parents=True, exist_ok=True)
            if index:
                shutil.copy2(self.folder / "reference.wav", folder / "reference.wav")
            profile=dict(id=identity, name=name + " · " + ("Qwen" if engine == "qwen-base" else CATALOG[engine].get("tag",CATALOG[engine]["name"])), base_name=name, engine=engine,
                transcript=text, duration=self.info["duration"], status="draft")
            if addition:
                profile.update(name=old["name"],transcript=old["transcript"],duration=old["duration"],samples=[*old.get("samples",[]),addition],previous_version=self.append_identity,family_id=old.get("family_id",self.append_identity))
            elif getattr(self,"editing_samples",None):
                profile["samples"]=self.editing_samples
                if getattr(self,"editing_family",None):profile.update(family_id=self.editing_family,previous_version=self.edit_identity)
            atomic_json(folder / "profile.json",profile)
            self.variants.append((identity,engine))
        self.pending_variants = list(self.variants)
        self.busy = True
        self.status.setText(tr("Подготавливаю голос. Текущее чтение будет остановлено…"))
        self.refresh()
        self.window.prepare_clone(self)

    def prepared(self):
        self.busy = False
        self.closed = True
        self.accept()

    def failed(self, message):
        self.busy = False
        if getattr(self,"append_identity",None) and (self.folder/"addition.wav").exists():
            shutil.copy2(self.folder/"addition.wav",self.folder/"reference.wav")
        self.status.setText(tr(message))
        self.refresh()

    def cleanup(self):
        for identity in {self.identity, *(i for i,_ in getattr(self,"variants",[]))}:
            folder = clone_folder(identity)
            if folder.exists() and folder.parent == (DATA / "voices" / "library").resolve():
                shutil.rmtree(folder)

    def reject(self):
        self.closed = True
        if self.task:
            self.task.cancel.set()
        if self.stream:
            self.stop_recording()
        self.window.cancel_clone(self)
        if not self.busy:
            self.cleanup()
        super().reject()
