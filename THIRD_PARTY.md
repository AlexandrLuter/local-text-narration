# Third-party components · Сторонние компоненты

[English](#english) · [Русский](#русский)

## English

- [Qwen3-TTS VoiceDesign](https://huggingface.co/Qwen/Qwen3-TTS-12Hz-1.7B-VoiceDesign) and [Qwen3-TTS Base](https://huggingface.co/Qwen/Qwen3-TTS-12Hz-1.7B-Base) (Apache-2.0) supply the model weights downloaded during setup. [Qwen3-TTS](https://github.com/QwenLM/Qwen3-TTS) and [Faster Qwen3-TTS](https://github.com/andimarafioti/faster-qwen3-tts) provide inference.
- [PyTorch](https://github.com/pytorch/pytorch/tree/v2.7.1) packages use the BSD license. Bundled NVIDIA components have their own terms. [PySide6](https://doc.qt.io/qtforpython-6/licenses.html) is used under the LGPL distribution terms. [PyAV](https://github.com/PyAV-Org/PyAV) is BSD, and its bundled [FFmpeg](https://ffmpeg.org/legal.html) components have their own licenses. Package notices apply to their respective components. See [requirements.lock.txt](requirements.lock.txt) for exact dependency versions.
- The [Python Software Foundation](https://www.python.org/downloads/release/python-3119/) supplies the Windows x64 embedded runtime obtained during setup.
- [LocalText2Voice](https://github.com/estebanstifli/LocalText2Voice) by estebanstifli was an architectural reference. Its source is excluded from this application.
- The English interface catalog was initially drafted locally using [Helsinki-NLP OPUS-MT Russian–English](https://huggingface.co/Helsinki-NLP/opus-mt-ru-en) under CC BY 4.0, then edited for the application. Setup does not install that translation model.

## Русский

- Веса [Qwen3-TTS VoiceDesign](https://huggingface.co/Qwen/Qwen3-TTS-12Hz-1.7B-VoiceDesign) и [Qwen3-TTS Base](https://huggingface.co/Qwen/Qwen3-TTS-12Hz-1.7B-Base) распространяются по Apache-2.0 и скачиваются при настройке. Для синтеза используются [Qwen3-TTS](https://github.com/QwenLM/Qwen3-TTS) и [Faster Qwen3-TTS](https://github.com/andimarafioti/faster-qwen3-tts).
- Пакеты [PyTorch](https://github.com/pytorch/pytorch/tree/v2.7.1) используют лицензию BSD. У включённых компонентов NVIDIA собственные условия. Для [PySide6](https://doc.qt.io/qtforpython-6/licenses.html) используются условия LGPL-поставки. [PyAV](https://github.com/PyAV-Org/PyAV) использует BSD, а включённые компоненты [FFmpeg](https://ffmpeg.org/legal.html) имеют собственные лицензии. Условия пакетов применяются к соответствующим компонентам. Точные версии указаны в [requirements.lock.txt](requirements.lock.txt).
- Встраиваемое окружение для Windows x64 скачивается у [Python Software Foundation](https://www.python.org/downloads/release/python-3119/).
- [LocalText2Voice](https://github.com/estebanstifli/LocalText2Voice) автора estebanstifli послужил архитектурным референсом. Его исходники отсутствуют в составе приложения.
- Черновик английского интерфейса подготовлен локально с помощью модели [Helsinki-NLP OPUS-MT Russian–English](https://huggingface.co/Helsinki-NLP/opus-mt-ru-en) под CC BY 4.0 и затем отредактирован. При установке модель перевода не скачивается.
