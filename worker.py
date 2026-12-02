"""Persistent CUDA model process. stdout is a JSON-lines protocol only."""
import contextlib
import hashlib
import json
import os
import queue
import sys
import threading
import time
import traceback
import types

os.environ["HF_HUB_OFFLINE"] = "1"
os.environ["TRANSFORMERS_OFFLINE"] = "1"
os.environ["HF_HUB_DISABLE_TELEMETRY"] = "1"
os.environ["TOKENIZERS_PARALLELISM"] = "false"
os.environ["OMP_NUM_THREADS"] = "4"
os.environ["MKL_NUM_THREADS"] = "4"
from core import CATALOG, DATA, MODELS, ROOT, VOICES, atomic_json, clone_folder, clone_profile, voice_signature, installed, reading_segments, style_instruction

if "--omni" in sys.argv:
    sys.path.insert(0, str(ROOT / "runtime" / "engines" / "omni"))

protocol = sys.stdout
jobs = queue.Queue()
events = {}
permits = {}
lock = threading.Lock()

OMNI_REFERENCE_TEXT = "Сегодня мы спокойно читаем текст. Голос звучит ровно и естественно. The same narrator continues reading clearly."
QWEN_REFERENCE_TEXT = "Спокойный голос читает этот текст ровно и ясно, сохраняя естественный тембр и интонацию."


def qwen_reference_path(key, command, instruction):
    profile = dict(model=key, voice=command.get("voice", "Ryan"))
    if key == "qwen-design":
        profile["voice"] = command.get("voice_description", "A clear, calm narrator.")
    profile["instruction"] = instruction if key != "qwen06" else ""
    if command.get("narrator_id"):
        profile["narrator_id"] = command["narrator_id"]
    identity = hashlib.sha256(("qwen-reference-v1:" + json.dumps(profile, sort_keys=True)).encode()).hexdigest()[:24]
    return DATA / "voices" / "qwen" / (identity + ".wav")


def load_qwen(key, progress=None):
    import torch
    from faster_qwen3_tts import FasterQwen3TTS
    if progress:
        progress("Загрузка весов модели")
    model = FasterQwen3TTS.from_pretrained(str(MODELS / key), device="cuda:0",
        dtype=torch.bfloat16, attn_implementation="sdpa", local_files_only=True, max_seq_len=1024)
    if progress:
        progress("Веса модели загружены", done=True)
        progress("Подготовка CUDA и прогрев модели")
    fast_causal_masks(model)
    with torch.inference_mode():
        model.warmup(prefill_len=100)
        model.talker_graph.set_generation_state(torch.ones(1, 100, dtype=torch.long, device="cuda:0"), None)
    if progress:
        progress("Модель готова", done=True)
    return model


def create_qwen_reference(key, command, instruction, path, model=None):
    import numpy as np
    import soundfile as sf
    if model is None:
        model = load_qwen(key)
    arguments = dict(text=QWEN_REFERENCE_TEXT, language="Russian", do_sample=True,
                     temperature=.65, max_new_tokens=256)
    if key == "qwen-design":
        audio, rate = model.generate_voice_design(instruct=command.get("voice_description", "A clear, calm narrator.") + " " + instruction, **arguments)
    else:
        audio, rate = model.generate_custom_voice(speaker=command.get("voice", "Ryan"),
            instruct=instruction if key == "qwen17" else None, **arguments)
    samples = np.asarray(audio[0], dtype=np.float32)
    if samples.ndim != 1 or samples.size < rate or not np.isfinite(samples).all() or np.max(np.abs(samples)) < .001:
        raise ValueError("Не удалось создать голосовой образец Qwen. Повторите чтение.")
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    sf.write(str(temporary), samples, rate, format="WAV")
    os.replace(temporary, path)


def qwen_voice_prompt(model, reference, ref_text=QWEN_REFERENCE_TEXT, profile=None):
    import torch
    path = reference.with_suffix(".pt")
    signature = voice_signature(reference.parent,profile) if profile else hashlib.sha256(reference.read_bytes() + ref_text.encode("utf-8")).hexdigest()
    if path.exists():
        saved = torch.load(path, map_location="cpu", weights_only=True)
        if saved.get("_signature") == signature or ("_signature" not in saved and ref_text == QWEN_REFERENCE_TEXT and not (profile and profile.get("samples"))):
            return saved
    items = model.model.create_voice_clone_prompt(ref_audio=str(reference),
        ref_text=ref_text, x_vector_only_mode=False)
    if profile and profile.get("samples"):
        extras=model.model.create_voice_clone_prompt(ref_audio=[str(reference.parent/s["file"]) for s in profile["samples"]],x_vector_only_mode=True)
        # Keep the original ICL reference/prosody; refine only the speaker centroid.
        items[0].ref_spk_embedding=torch.stack([items[0].ref_spk_embedding,*[p.ref_spk_embedding for p in extras]]).mean(dim=0)
    prompt = model.model._prompt_items_to_voice_clone_prompt(items)
    saved = {key: [value.detach().cpu() if torch.is_tensor(value) else value for value in values]
             for key, values in prompt.items()}
    saved["_signature"] = signature
    temporary = path.with_suffix(".tmp")
    torch.save(saved, temporary)
    os.replace(temporary, path)
    return prompt


def omni_voice_prompt(model, attributes, cache, narrator_id=""):
    """Design once; reuse the same encoded speaker, including after worker restart."""
    from omnivoice import VoiceClonePrompt
    import numpy as np
    import torch
    key = hashlib.sha256(("omni-reference-v1:" + attributes + (":" + narrator_id if narrator_id else "")).encode("utf-8")).hexdigest()[:24]
    if key not in cache:
        folder = DATA / "voices" / "omni"
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / (key + ".pt")
        if path.exists():
            prompt = VoiceClonePrompt.load(str(path))
        else:
            with torch.inference_mode():
                audio = np.asarray(model.generate(text=OMNI_REFERENCE_TEXT, instruct=attributes, num_step=32)[0], dtype=np.float32)
                if audio.ndim != 1 or audio.size < 24000 or not np.isfinite(audio).all() or np.max(np.abs(audio)) < .001:
                    raise ValueError("Не удалось создать голосовой образец OmniVoice. Повторите чтение.")
                prompt = model.create_voice_clone_prompt(ref_audio=(torch.from_numpy(audio), 24000), ref_text=OMNI_REFERENCE_TEXT)
            temporary = path.with_suffix(".tmp")
            prompt.save(str(temporary))
            os.replace(temporary, path)
        cache[key] = prompt
    return cache[key], key


def emit(kind, **data):
    with lock:
        protocol.write(json.dumps(dict(type=kind, **data), ensure_ascii=False) + "\n")
        protocol.flush()


class WorkProgress:
    """A request's finite plan: completed operations, never an estimated duration."""
    def __init__(self, identity, total):
        self.identity, self.total, self.completed = identity, total, 0

    def step(self, detail, done=False):
        if done:
            self.completed += 1
        if self.completed > self.total:
            raise ValueError("Progress exceeded the request plan")
        emit("work_progress", id=self.identity, completed=self.completed, total=self.total, detail=detail)


def receive():
    for line in sys.stdin:
        try:
            command = json.loads(line)
            if command["type"] == "cancel":
                for event in list(events.values()):
                    event.set()
            elif command["type"] == "consumed":
                if command["id"] in permits:
                    permits[command["id"]].release()
            else:
                event = threading.Event()
                events[command["id"]] = event
                permits[command["id"]] = threading.Semaphore(20)
                jobs.put((command, event))
        except (ValueError, KeyError):
            continue
    os._exit(0)  # Parent exited: release GPU immediately, no orphan process.


def fast_causal_masks(model):
    """Vectorize the pinned runtime's per-position mask table for batch-one TTS."""
    import torch
    graph = model.talker_graph
    original = graph._build_attention_masks
    def build(self, attention_mask=None):
        # ponytail: single-batch full causal mask; upstream handles other configurations.
        if self.model.config.sliding_window is not None or (attention_mask is not None and attention_mask.shape[0] != 1):
            return original(attention_mask)
        positions = torch.arange(self.max_seq_len, device=self.device)
        allowed = positions[:, None] >= positions[None, :]
        if attention_mask is not None:
            allowed &= attention_mask[0].bool()[None, :]
        self.attn_mask_table = list(allowed[:, None, None, None, :].unbind(0))
        if self.attn_mask is None:
            self.attn_mask = self.attn_mask_table[0].clone()
        else:
            self.attn_mask.copy_(self.attn_mask_table[0])
    graph._build_attention_masks = types.MethodType(build, graph)


def main():
    import numpy as np
    import soundfile as sf
    import torch
    omni = "--omni" in sys.argv
    if omni:
        from omnivoice import OmniVoice
    else:
        import qwen_tts  # Load native dependency DLLs before starting CUDA/OpenMP pools.
        from faster_qwen3_tts import FasterQwen3TTS

    if not torch.cuda.is_available():
        emit("fatal", message="CUDA недоступна. Установите совместимый драйвер NVIDIA и перезапустите приложение.")
        return
    torch.set_num_threads(4)
    torch.backends.cuda.matmul.allow_tf32 = True
    emit("ready", gpu=torch.cuda.get_device_name(), cuda=torch.version.cuda)
    model = None
    design_model = None
    selected = None
    voice_prompts = {}
    threading.Thread(target=receive, daemon=True).start()
    while True:
        command, event = jobs.get()
        identity = command["id"]
        exporter=None
        try:
            if event.is_set():
                emit("done", id=identity, cancelled=True)
                continue
            if command["type"] == "unload":
                model = design_model = selected = None
                voice_prompts.clear()
                voice_prompt = None
                import gc
                gc.collect()
                torch.cuda.empty_cache()
                emit("unloaded", id=identity, memory_mb=round(torch.cuda.memory_allocated() / 1024**2))
                emit("done", id=identity, cancelled=False)
                continue
            key = command["model"]
            if key not in CATALOG or not installed(key):
                raise ValueError("Модель не скачана или её файлы повреждены. Откройте «Голоса и модели» и скачайте её.")
            kind = CATALOG[key].get("kind", "custom")
            if (kind == "omni") != omni:
                raise ValueError("Смените модель через каталог, чтобы запустить её движок.")
            voice = command.get("voice", "Ryan")
            if voice not in VOICES:
                raise ValueError("Неизвестный голос")
            instruction = style_instruction(command.get("style", "neutral"), command.get("emotion_strength", 50), command.get("style_prompt", ""))
            clone_id = command.get("clone_voice", "")
            cloning = command["type"] == "prepare_clone"
            profile = clone_profile(clone_id, ready=not cloning) if clone_id else None
            if kind == "clone" and profile is None:
                raise ValueError("Сначала выберите или добавьте свой голос в «Голоса и модели».")
            if profile and profile["engine"] != ("omni" if omni else "qwen-base"):
                raise ValueError("Выберите движок, для которого подготовлен этот голос.")
            reference_text = profile["transcript"] if profile else QWEN_REFERENCE_TEXT
            reference = clone_folder(clone_id) / "reference.wav" if profile else qwen_reference_path(key, command, instruction) if not omni else None
            new_reference = reference is not None and not reference.exists() and not profile
            parts = reading_segments(command["text"], command.get("pronunciation", "smooth")) if command["type"] in ("speak","export") else []
            drop_base = bool(new_reference and design_model is None and model is not None
                             and torch.cuda.mem_get_info()[0] < 6 * 1024**3)
            load_design = bool(new_reference and design_model is None)
            load_base = model is None or drop_base
            # Each load has two confirmed units: weights and CUDA warmup.
            total = 2 + 2 * load_design + int(bool(new_reference)) + 2 * load_base + len(parts)
            if command["type"] == "export":
                total += 2  # Finalize WAV, then the UI atomically saves the destination.
            if cloning:
                total += 1  # Persist the prepared voice profile.
            progress = WorkProgress(identity, total)
            progress.step("Движок запущен, запрос проверен", done=True)
            if model is None or selected != key or new_reference:
                import gc
                emit("loading", id=identity, model=key)
                start = time.perf_counter()
                if omni:
                    model = None
                    gc.collect()
                    torch.cuda.empty_cache()
                    model = OmniVoice.from_pretrained(str(MODELS / key), device_map="cuda:0",
                        dtype=torch.bfloat16, attn_implementation="sdpa", local_files_only=True)
                else:
                    if new_reference:
                        emit("preparing_voice", id=identity)
                        if design_model is None:
                            # Reserve ~4 GiB for weights/graphs and 2 GiB for synthesis.
                            if drop_base:
                                model = None
                                gc.collect()
                                torch.cuda.empty_cache()
                            design_model = load_qwen(key, progress.step)
                        if not event.is_set():
                            emit("preparing_voice", id=identity)
                            progress.step("Создание эталона голоса")
                            create_qwen_reference(key, command, instruction, reference, model=design_model)
                            progress.step("Эталон голоса создан", done=True)
                    if event.is_set():
                        emit("done", id=identity, cancelled=True)
                        continue
                    if model is None:
                        if design_model is not None and torch.cuda.mem_get_info()[0] < 6 * 1024**3:
                            design_model = None
                            gc.collect()
                            torch.cuda.empty_cache()
                        model = load_qwen("qwen-base", progress.step)
                selected = key
                emit("loaded", id=identity, model=key, seconds=round(time.perf_counter() - start, 2),
                     memory_mb=round(torch.cuda.memory_allocated() / 1024**2))
            if event.is_set():
                emit("done", id=identity, cancelled=True)
                continue
            progress.step("Подготовка признаков голоса")
            if omni and profile:
                from omnivoice import VoiceClonePrompt
                prompt_path = clone_folder(clone_id) / "omni.pt"
                voice_key = "clone:" + clone_id
                if cloning:
                    voice_prompts.pop(voice_key, None)
                if voice_key not in voice_prompts:
                    if prompt_path.exists() and not cloning:
                        voice_prompts[voice_key] = VoiceClonePrompt.load(str(prompt_path))
                    else:
                        audio, rate = sf.read(str(reference), dtype="float32")
                        prompt = model.create_voice_clone_prompt(ref_audio=(torch.from_numpy(audio), rate), ref_text=reference_text)
                        temporary = prompt_path.with_suffix(".tmp")
                        prompt.save(str(temporary))
                        os.replace(temporary, prompt_path)
                        voice_prompts[voice_key] = prompt
                voice_prompt = voice_prompts[voice_key]
                emit("voice_reference", id=identity, reference=voice_key)
            elif omni:
                emit("preparing_voice", id=identity)
                voice_prompt, voice_key = omni_voice_prompt(model, command.get("omni_attributes", "female, low pitch"), voice_prompts, command.get("narrator_id", ""))
                emit("voice_reference", id=identity, reference=voice_key)
            else:
                voice_key = "clone:" + clone_id if profile else reference.stem
                if cloning:
                    voice_prompts.pop(voice_key, None)
                if voice_key not in voice_prompts:
                    emit("preparing_voice", id=identity)
                    voice_prompts[voice_key] = qwen_voice_prompt(model, reference, reference_text,profile)
                voice_prompt = voice_prompts[voice_key]
                emit("voice_reference", id=identity, reference=voice_key)
            if event.is_set():
                emit("done", id=identity, cancelled=True)
                continue
            progress.step("Голос подготовлен", done=True)
            if cloning:
                if not event.is_set():
                    profile["status"] = "ready"
                    profile["signature"] = voice_signature(reference.parent,profile)
                    atomic_json(clone_folder(clone_id) / "profile.json", profile)
                    progress.step("Голосовой профиль сохранён", done=True)
                    emit("clone_prepared", id=identity, clone_voice=clone_id, model=key)
                emit("done", id=identity, cancelled=event.is_set())
                continue
            if command["type"] == "preload":
                emit("done", id=identity, cancelled=event.is_set())
                continue
            output = DATA / "audio" / f"worker-{os.getpid()}"
            output.mkdir(parents=True, exist_ok=True)
            if command['type']=='export':
                from playback import AudioFile
                exporter=AudioFile(DATA/'audio'/f'export-{os.getpid()}-{identity}.wav',command.get('speed',1),command.get('pitch',0))
            audio_index = 0
            for index, (text, language) in enumerate(parts):
                if event.is_set():
                    break
                progress.step(f"Озвучка фрагмента {index + 1} из {len(parts)}")
                emit("generating", id=identity, index=index, total=len(parts), text=text)
                start = time.perf_counter()
                if omni:
                    def omni_stream():
                        with torch.inference_mode():
                            audio = model.generate(text=text, language=None if language == "Auto" else language,
                                voice_clone_prompt=voice_prompt, num_step=48 if profile else 32)[0]
                        for begin in range(0, len(audio), 24000):
                            yield audio[begin:begin + 24000], 24000, {}
                    stream = omni_stream()
                else:
                    arguments = dict(text=text, language=language, do_sample=True, temperature=.65,
                                     max_new_tokens=512, chunk_size=8)
                    stream = model.generate_voice_clone_streaming(voice_clone_prompt=voice_prompt,
                        ref_text=reference_text, non_streaming_mode=True, append_silence=False, **arguments)
                try:
                    for audio, rate, timing in stream:
                        if event.is_set():
                            break
                        samples = np.asarray(audio, dtype=np.float32)
                        if not samples.size:
                            continue
                        if not np.isfinite(samples).all():
                            raise ValueError("Модель вернула некорректное аудио")
                        if exporter:
                            exporter.append(samples,rate)
                            continue
                        path = output / f"{identity}-{audio_index}.wav"
                        sf.write(str(path), samples, rate)
                        while not event.is_set() and not permits[identity].acquire(timeout=.1):
                            pass
                        if event.is_set():
                            path.unlink(missing_ok=True)
                            break
                        emit("audio", id=identity, index=index, chunk=audio_index, total=len(parts), path=str(path), text=text,
                             seconds=round(time.perf_counter() - start, 2), duration=round(len(samples) / rate, 2))
                        audio_index += 1
                        start = time.perf_counter()
                finally:
                    stream.close()
                if not event.is_set():
                    progress.step(f"Обработано фрагментов: {index + 1} из {len(parts)}", done=True)
            if exporter and not event.is_set():
                progress.step("Сборка WAV")
                path = exporter.finish()
                progress.step("WAV готов к сохранению", done=True)
                emit('exported', id=identity, path=path)
            emit("done", id=identity, cancelled=event.is_set())
        except Exception as exc:
            traceback.print_exc(file=sys.stderr)
            emit("error", id=identity, message=str(exc))
        finally:
            if exporter:exporter.close()
            events.pop(identity, None)
            permits.pop(identity, None)


if __name__ == "__main__":
    sys.stdin.reconfigure(encoding="utf-8")
    protocol.reconfigure(encoding="utf-8", line_buffering=True)
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    sys.stdout = sys.stderr
    try:
        main()
    except Exception as exc:
        traceback.print_exc(file=sys.stderr)
        emit("fatal", message=str(exc))
