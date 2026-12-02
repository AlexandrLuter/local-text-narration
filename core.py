"""Portable settings, text segmentation and the verified Qwen model catalog."""
import hashlib
import json
import os
import re
from stat import S_ISREG
import time
import wave
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
MODELS = ROOT / "models"
THEME_NAMES = {
    "classic": "Классическая",
    "alpine": "Закат в горах",
    "forest": "Лесной атлас",
    "gold": "Графит и золото",
    "calm": "Calm System",
}

DEFAULTS = dict(language="ru", theme="classic", hidden_builtin_presets=[], model="qwen-design", voice="Ryan", mode="replace", idle_minutes=15,
                close_to_tray=True, autostart=False, start_in_tray=True,
                preload=False, hotkey="Ctrl+Alt+Space", speed=1.0, volume=80,
                pitch=0, style="neutral", emotion_strength=50, style_prompt="", pronunciation="smooth", voice_preset="custom",
                voice_description="A warm, clear adult narrator with a natural, calm voice.",
                omni_attributes="female, low pitch", clone_voice="", narrator_id="")
STYLES = {"neutral": ("Нейтрально", ""), "calm": ("Спокойно", "Speak calmly and reassuringly."),
          "happy": ("Радостно", "Speak with happiness and enthusiasm."),
          "serious": ("Серьёзно", "Speak seriously and confidently."),
          "sad": ("Грустно", "Speak with sadness and a gentle, subdued tone."),
          "whisper": ("Шёпотом", "Whisper softly."),
          "expressive": ("Выразительно", "Read expressively with natural emphasis and varied intonation."),
          "warm": ("Тепло и дружелюбно", "Read warmly and kindly, with gentle, restrained emotion."),
          "narration": ("Ровный рассказ", "Read as an even, natural audiobook narrator, without theatrical emphasis."),
          "documentary": ("Документально", "Read in a factual, composed documentary narration style."),
          "news": ("Новости", "Read clearly in a professional newsreader style."),
          "explanation": ("Объяснение", "Explain patiently and clearly, with natural pauses."),
          "bedtime": ("Перед сном", "Read softly and slowly, in a soothing bedtime storytelling style."),
          "confident": ("Уверенно", "Speak with steady, composed confidence, without shouting."),
          "energetic": ("Энергично", "Speak energetically with lively but clear delivery."),
          "tender": ("Нежно", "Speak gently and tenderly, without exaggerated emotion."),
          "angry": ("Сердито", "Speak with controlled anger and firm emphasis."),
          "fearful": ("Испуганно", "Speak with fear and a slightly trembling delivery."),
          "surprised": ("Удивлённо", "Speak with surprise and incredulity."),
          "excited": ("Взволнованно", "Speak with excited anticipation."),
          "ironic": ("Иронично", "Read with subtle, dry irony and restrained emphasis."),
          "dramatic": ("Драматично", "Read dramatically, with deliberate pauses and strong emphasis."),
          "slow": ("Медленно и чётко", "Read slowly and articulate every word clearly."),
          "brisk": ("Бодро и быстро", "Read briskly while preserving clear articulation."),
          "custom": ("Своя инструкция", "")}
VOICE_PRESETS = {
    "sponge": dict(name="Губка Боб — стилизация", style="expressive", emotion_strength=65,
        voice_description="An adult male cartoon character with a high, bright, nasal, squeaky voice, playful bouncy delivery and clearly articulated Russian. One consistent speaker.",
        style_prompt="Playful, energetic cartoon delivery with comedic surprise. Keep the same timbre throughout."),
    "rus": dict(name="Русы против ящеров — стилизация", style="serious", emotion_strength=65,
        voice_description="A deep, resonant adult male narrator with a rough chest voice, booming theatrical Russian heroic delivery and clear Russian diction. One consistent speaker.",
        style_prompt="Epic, emphatic warrior narration with mock-serious bravado and comic exaggeration, without harsh shouting.")}
for key, title, description, manner in (
    ("neutral_male", "Нейтральный · мужской", "An adult male narrator with a clear mid-low voice, natural resonance and precise Russian diction. One consistent speaker.", "neutral"),
    ("neutral_female", "Нейтральный · женский", "An adult female narrator with a clear medium-pitched voice, natural resonance and precise Russian diction. One consistent speaker.", "neutral"),
    ("warm_male", "Тёплый · мужской", "An adult male narrator with a warm, mellow low-mid voice, soft resonance and clear Russian diction. One consistent speaker.", "warm"),
    ("warm_female", "Тёплый · женский", "An adult female narrator with a warm, soft medium-pitched voice, smooth resonance and clear Russian diction. One consistent speaker.", "warm"),
    ("calm_low", "Спокойный · низкий", "A mature male narrator with a deep, smooth, relaxed voice and clear Russian diction, without growling. One consistent speaker.", "calm"),
    ("gentle_story", "Мягкий рассказчик", "An adult female storyteller with a soft, rounded mid-low voice, gentle resonance and clear Russian diction. One consistent speaker.", "narration")):
    VOICE_PRESETS[key] = dict(name=title, style=manner, emotion_strength=25,
                             voice_description=description, style_prompt="")

VOICES = {"Ryan": "Мужской · выразительный", "Aiden": "Мужской · спокойный",
          "Serena": "Женский · тёплый", "Vivian": "Женский · яркий",
          "Uncle_Fu": "Мужской · низкий", "Dylan": "Мужской · пекинский диалект",
          "Eric": "Мужской · сычуаньский диалект", "Ono_Anna": "Женский · японский профиль",
          "Sohee": "Женский · корейский профиль"}
CATALOG = {
    "qwen-design": dict(name="Qwen3 · VoiceDesign", repo="Qwen/Qwen3-TTS-12Hz-1.7B-VoiceDesign",
                   size="4.5 ГБ + общий Base", kind="design", description="Создание голоса по описанию · затем чтение сохранённым диктором"),
    "qwen-base": dict(name="Qwen3 · закрепление голоса", repo="Qwen/Qwen3-TTS-12Hz-1.7B-Base",
                   size="4.5 ГБ", kind="clone", description="Клонирование ваших голосов · полный эталон · быстрый поток речи"),
}


def model_voices(key):
    """Voice identifiers belong to a model, never to a global speaker list."""
    if CATALOG[key].get("kind", "custom") == "custom":
        return VOICES
    if key == "xtts2":
        return {name:"Готовый диктор XTTS · RU / EN" for name in (
            "Claribel Dervla","Daisy Studious","Gracie Wise","Tammie Ema","Alison Dietlinde","Ana Florence",
            "Andrew Chipper","Badr Odhiambo","Dionisio Schuyler","Royston Min","Viktor Eka","Abrahan Mack")}
    if CATALOG[key].get("kind") == "external":
        return {"default": "Нейтральный рассказчик · синтетический эталон Qwen"}
    return {}
SAMPLE = "Это локальная озвучка текста. Open source делает технологии доступнее. Открой GitHub и запусти workflow."


def atomic_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(temporary, path)


def settings():
    try:
        saved = json.loads((DATA / "settings.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        saved = {}
    if not isinstance(saved, dict):
        saved = {}
    result = DEFAULTS | {k: v for k, v in saved.items() if k in DEFAULTS}
    if not isinstance(result["model"], str) or result["model"] not in CATALOG or CATALOG[result["model"]].get("hidden"):
        result["model"] = DEFAULTS["model"]
    bank = model_voices(result["model"])
    if not isinstance(result["voice"], str) or (bank and result["voice"] not in bank):
        result["voice"] = next(iter(bank), "Ryan")
    for key, low, high in [("idle_minutes", 0, 240), ("speed", .5, 2), ("volume", 0, 100),
                           ("pitch", -6, 6), ("emotion_strength", 0, 100)]:
        try:
            result[key] = max(low, min(high, float(result[key])))
        except (TypeError, ValueError):
            result[key] = DEFAULTS[key]
    if not isinstance(result["hotkey"], str) or not result["hotkey"] or len(result["hotkey"]) > 80:
        result["hotkey"] = DEFAULTS["hotkey"]
    if result["mode"] not in ("replace", "queue"):
        result["mode"] = "replace"
    for key in ("close_to_tray", "autostart", "start_in_tray", "preload"):
        result[key] = result[key] if isinstance(result[key], bool) else DEFAULTS[key]
    if result["language"] not in ("ru", "en"):
        result["language"] = "ru"
    if not isinstance(result["theme"], str) or result["theme"] not in THEME_NAMES:
        result["theme"] = "classic"
    hidden = result["hidden_builtin_presets"]
    result["hidden_builtin_presets"] = [key for key in VOICE_PRESETS if isinstance(hidden, list) and key in hidden]
    if not isinstance(result["style"], str) or result["style"] not in STYLES:
        result["style"] = "neutral"
    if result["pronunciation"] not in ("smooth", "strict"):
        result["pronunciation"] = "smooth"
    if not isinstance(result["voice_preset"], str) or (result["voice_preset"] not in ("custom", *VOICE_PRESETS) and result["voice_preset"] not in user_presets()):
        result["voice_preset"] = "custom"
    if result["voice_preset"] in result["hidden_builtin_presets"]:
        result["voice_preset"] = "custom"
    try:
        if result["clone_voice"]:
            clone_profile(result["clone_voice"])
    except (ValueError, OSError):
        result["clone_voice"] = ""
    for key in ("style_prompt", "voice_description", "omni_attributes"):
        result[key] = result[key][:1000] if isinstance(result[key], str) else DEFAULTS[key]
    if result["style_prompt"].strip():
        result["style"] = "custom"
    if not isinstance(result["narrator_id"],str) or not re.fullmatch(r"[a-f0-9]{32}|",result["narrator_id"]):
        result["narrator_id"] = ""
    return result


def style_instruction(style="neutral", strength=50, prompt=""):
    # A custom instruction replaces the preset, including legacy saved combinations.
    if prompt.strip():
        return prompt.strip()
    instruction = STYLES.get(style, STYLES["neutral"])[1]
    if instruction:
        degree = "Subtle" if strength < 35 else "Strong" if strength > 70 else "Moderate"
        instruction += f" {degree} emotional intensity."
    return " ".join(part for part in (instruction, prompt.strip()) if part) or "Read naturally in a neutral, even tone. Avoid dramatic emphasis and exaggerated emotion."


def clone_folder(identity):
    if not isinstance(identity, str) or not re.fullmatch(r"[a-f0-9]{32}", identity):
        raise ValueError("Недопустимый идентификатор голоса")
    root = (DATA / "voices" / "library").resolve()
    folder = (root / identity).resolve()
    if not folder.is_relative_to(root):
        raise ValueError("Недопустимый путь голоса")
    return folder


def clone_profile(identity, ready=True):
    folder = clone_folder(identity)
    try:
        value = json.loads((folder / "profile.json").read_text(encoding="utf-8"))
        if (value["id"] != identity or value["engine"] not in ("qwen-base", "omni", *[k for k,v in CATALOG.items() if v.get("clone")]) or
                not isinstance(value["name"], str) or not 1 <= len(value["name"]) <= 80 or
                not isinstance(value["transcript"], str) or not 1 <= len(value["transcript"]) <= 1200 or
                not isinstance(value.get("duration"), (int, float)) or not 2.5 <= value["duration"] <= 15 or
                (ready and value["status"] != "ready") or not (folder / "reference.wav").is_file() or
                not (folder / "reference.wav").resolve().is_relative_to(folder) or (folder / "reference.wav").stat().st_size > 2 * 1024**2):
            raise ValueError()
        samples=value.get("samples",[])
        for field in ("previous_version","family_id"):
            if field in value and (not isinstance(value[field],str) or not re.fullmatch(r"[a-f0-9]{32}",value[field]) or (field=="previous_version" and value[field]==identity)):
                raise ValueError()
        if not isinstance(samples,list) or len(samples)>7 or (samples and value["engine"] not in ("qwen-base","xtts2")):
            raise ValueError()
        names=set()
        for sample in samples:
            name=sample["file"]
            if not isinstance(name,str) or not re.fullmatch(r"sample-[0-9]{2}\.wav",name) or name in names:
                raise ValueError()
            names.add(name)
            path=folder/name
            if not path.resolve().is_relative_to(folder) or not path.is_file() or path.stat().st_size>2*1024**2:
                raise ValueError()
            if not isinstance(sample.get("text"),str) or not 1<=len(sample["text"])<=1200 or not isinstance(sample.get("duration"),(int,float)) or not 2.5<=sample["duration"]<=15:
                raise ValueError()
            with wave.open(str(path)) as audio:
                if audio.getnchannels()!=1 or audio.getframerate()!=24000 or audio.getsampwidth()!=2 or abs(audio.getnframes()/24000-sample["duration"])>.1:
                    raise ValueError()
        if ready and value.get("signature") != voice_signature(folder,value):
            raise ValueError()
        if ready:
            features = folder / ("reference.pt" if value["engine"] == "qwen-base" else "omni.pt" if value["engine"] == "omni" else "prepared.json")
            if not features.is_file() or not features.resolve().is_relative_to(folder) or features.stat().st_size > 5 * 1024**2:
                raise ValueError()
        return value
    except (OSError, ValueError, KeyError, TypeError, wave.Error, EOFError) as exc:
        raise ValueError("Голос отсутствует или ещё не подготовлен. Откройте «Голоса и модели».") from exc


def voice_signature(folder,profile):
    digest=hashlib.sha256((folder/"reference.wav").read_bytes()+profile["transcript"].encode("utf-8"))
    for sample in profile.get("samples",[]):
        digest.update(sample["file"].encode()+ (folder/sample["file"]).read_bytes()+sample["text"].encode("utf-8"))
    return digest.hexdigest()


def cloned_voices():
    result = []
    for folder in (DATA / "voices" / "library").glob("*"):
        try:
            raw=json.loads((folder/"profile.json").read_text(encoding="utf-8"))
            if isinstance(raw,dict) and raw.get("archived") is True:continue
            value=clone_profile(folder.name)
            if not value.get("archived",False):result.append(value)
        except (ValueError,OSError):
            pass
    return sorted(result, key=lambda item: item["name"].casefold())


def user_presets():
    try:
        values = json.loads((DATA / "presets.json").read_text(encoding="utf-8"))
        return {key: DEFAULTS | value for key, value in values.items() if isinstance(key, str) and (re.fullmatch(r"user:[a-f0-9]{32}", key) or key in VOICE_PRESETS)
                and isinstance(value, dict) and isinstance(value.get("name"), str)
                and 1 <= len(value["name"]) <= 80 and isinstance(value.get("model"), str) and value.get("model") in CATALOG
                and CATALOG[value["model"]].get("kind") != "asr"
                and all(isinstance(value.get(field, default), type(default)) for field, default in DEFAULTS.items())
                and value.get("style", "neutral") in STYLES and (value.get("clone_voice") or not model_voices(value["model"]) or value.get("voice", "Ryan") in model_voices(value["model"]))}
    except (OSError, ValueError, AttributeError, TypeError):
        return {}


def reading_segments(text, pronunciation="smooth"):
    if pronunciation == "strict":
        return segments(text)
    # Keep complete mixed-language sentences together to preserve prosody/context.
    clean = re.sub(r"\s+", " ", text).strip()
    result = []
    pending = re.split(r"(?<=[.!?])\s+", clean)
    while pending:
        fragment = pending.pop(0).strip()
        if len(fragment) > 160:
            cut = fragment.rfind(" ", 0, 161)
            cut = cut if cut > 0 else 160
            pending.insert(0, fragment[cut:])
            fragment = fragment[:cut].strip()
        if not re.search(r"\w", fragment):
            continue
        language = "Auto" if re.search(r"[А-Яа-яЁё]", fragment) and re.search(r"[A-Za-z]", fragment) else "English" if re.search(r"[A-Za-z]", fragment) else "Russian"
        result.append((fragment, language))
    return result


def segments(text, limit=160):
    """Bounded sentences; Latin runs use English with the same speaker identity."""
    text = re.sub(r"\s+", " ", text).strip()
    if not text:
        return []
    runs = re.split(r"([A-Za-z][A-Za-z0-9]*(?:[ '\-][A-Za-z0-9]+)*)", text)
    result = []
    for run in runs:
        if not run.strip():
            continue
        language = "English" if re.search("[A-Za-z]", run) else "Russian"
        # Attach standalone punctuation to preceding speech rather than synthesize it.
        if not re.search(r"\w", run):
            if result:
                previous, lang = result[-1]
                result[-1] = (previous + run.strip(), lang)
            continue
        chunks = re.split(r"(?<=[.!?;:])\s+", run.strip())
        for chunk in chunks:
            while len(chunk) > limit:
                cut = chunk.rfind(" ", 0, limit + 1)
                cut = cut if cut > 0 else limit
                result.append((chunk[:cut].strip(), language))
                chunk = chunk[cut:].strip()
            if chunk:
                result.append((chunk, language))
    return result


def installed(model):
    folder = MODELS / model
    try:
        manifest = json.loads((folder / "installed.json").read_text(encoding="utf-8"))
        files = manifest["files"]
        if not files:
            return False
        for item in files:
            info = (folder / item["name"]).stat()
            if not S_ISREG(info.st_mode) or info.st_size != item["size"]:
                return False
        dependency = CATALOG[model].get("dependency")
        if model in ("qwen06", "qwen17", "qwen-design"):
            dependency = "qwen-base"
        return installed(dependency) if dependency else True
    except (OSError, KeyError, ValueError, TypeError):
        return False


def download_model(model, progress, cancelled):
    """Download only public weights/config, pin revision and verify LFS SHA-256."""
    repo = CATALOG[model]["repo"]
    folder = MODELS / model
    folder.mkdir(parents=True, exist_ok=True)
    headers = {"User-Agent": "LocalTextNarration/1.0"}
    with urllib.request.urlopen(urllib.request.Request(
            f"https://huggingface.co/api/models/{repo}?blobs=true", headers=headers), timeout=30) as response:
        info = json.load(response)
    revision = info["sha"]
    files = [f for f in info["siblings"] if f["rfilename"].endswith(
        (".json", ".safetensors", ".txt", ".model", ".md", ".jinja", ".bin", ".pt", ".pth", ".onnx", ".yaml", ".py")) or Path(f["rfilename"]).name.startswith("LICENSE")]
    if CATALOG[model].get("files"):
        files = [f for f in files if f["rfilename"] in CATALOG[model]["files"] or Path(f["rfilename"]).name.startswith("LICENSE")]
    files = [f for f in files if f["rfilename"] not in CATALOG[model].get("exclude", [])]
    total = sum(f.get("size", 0) for f in files)
    complete = 0
    for item in files:
        if cancelled.is_set():
            raise InterruptedError("Скачивание отменено. Уже полученные файлы сохранены.")
        name, size = item["rfilename"], item["size"]
        target = (folder / name).resolve()
        if not target.is_relative_to(folder.resolve()):
            raise ValueError("Недопустимый путь в каталоге модели")
        target.parent.mkdir(parents=True, exist_ok=True)
        expected_hash = (item.get("lfs") or {}).get("sha256")
        if target.exists() and target.stat().st_size == size:
            if not expected_hash or hashlib.file_digest(target.open("rb"), "sha256").hexdigest() == expected_hash:
                complete += size
                progress(int(complete * 100 / max(total, 1)), name)
                continue
        partial = target.with_suffix(target.suffix + ".part")
        for attempt in range(3):
            try:
                digest = hashlib.sha256()
                url = f"https://huggingface.co/{repo}/resolve/{revision}/{name}"
                with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=30) as source, partial.open("wb") as out:
                    written = 0
                    while block := source.read(1024 * 1024):
                        if cancelled.is_set():
                            raise InterruptedError("Скачивание отменено. Уже полученные файлы сохранены.")
                        out.write(block)
                        digest.update(block)
                        written += len(block)
                        progress(int((complete + written) * 100 / max(total, 1)), name)
                if written != size or (expected_hash and digest.hexdigest() != expected_hash):
                    raise ValueError(f"Проверка файла не пройдена: {name}")
                os.replace(partial, target)
                break
            except InterruptedError:
                raise
            except (OSError, ValueError):
                if attempt == 2:
                    raise
                time.sleep(attempt + 1)
        complete += size
    atomic_json(folder / "installed.json", dict(repo=repo, revision=revision,
                license=CATALOG[model].get("license", "Apache-2.0; audio_tokenizer: Boson Higgs Audio 2 Community License" if model == "omni" else "MIT" if model == "asr" else "Apache-2.0"), files=[dict(name=f["rfilename"], size=f["size"]) for f in files]))
    if CATALOG[model].get("dependency") and not installed(CATALOG[model]["dependency"]):
        download_model(CATALOG[model]["dependency"], progress, cancelled)
    if model in ("qwen06", "qwen17", "qwen-design") and not installed("qwen-base"):
        progress(0, "Скачиваю общий движок закрепления голоса Qwen Base")
        download_model("qwen-base", progress, cancelled)
    progress(100, "Модель готова")
