**English** · [Русский](README.ru.md)

# Local Text Narration by LuterForge · Read selected text aloud across Windows apps

![Local Text Narration by LuterForge: a line of text becomes a waveform for playback or a WAV file](assets/readme/banner.svg)

Select Russian or English text on a web page, in a document, in a terminal, or in another Windows app. Press **Ctrl+Alt+Space** to hear it read aloud without leaving the window. Local Text Narration by LuterForge works wherever Windows can access or copy the selection. After setup, Qwen generates speech offline on your NVIDIA GPU.

You can also paste text into the editor and save the narration as a WAV file.

Start by cloning this repository with a GitHub account that has access. You’ll need Windows x64, Python 3.11 with pip, a driver that supports CUDA 12.8, and an internet connection to install the packages and download the first two models.

![English demo of exporting guest-note.wav, changing the reading speed, and switching the theme](assets/readme/demo-en.gif)

Type a sample note, choose **Save WAV…** and save it as `guest-note.wav`. The app confirms the save when the audio is ready. The next chapters play the note at 1.4× and show the switch to Forest Atlas and back to Classic. [Still frame](assets/readme/demo-en.png)

![A script goes through Qwen on the computer’s GPU and becomes a WAV file](assets/readme/workflow-en.gif)

Download the models once. Qwen then turns the text into chunks of speech on your GPU, and the app writes them to a WAV file in the folder you choose. [Static diagram](assets/readme/workflow-en.svg)

## 📥 Quick start

1. Open PowerShell and run the commands below. The Python launcher `py -3.11` should point to a 64-bit Python 3.11 installation. If an earlier copy is running, quit it from the Windows notification area before launching this one.

   ```powershell
   git clone https://github.com/AlexandrLuter/local-text-narration.git
   Set-Location local-text-narration

   $archive = Join-Path ([IO.Path]::GetTempPath()) 'python-3.11.9-embed-amd64.zip'
   Invoke-WebRequest 'https://www.python.org/ftp/python/3.11.9/python-3.11.9-embed-amd64.zip' -OutFile $archive
   Expand-Archive -LiteralPath $archive -DestinationPath runtime
   @('python311.zip', '.', 'Lib\site-packages', '..', 'import site') |
     Set-Content runtime/python311._pth -Encoding ascii

   py -3.11 -m pip install --extra-index-url https://download.pytorch.org/whl/cu128 --target runtime/Lib/site-packages -r requirements.lock.txt
   wscript.exe .\Launch.vbs
   ```

2. In Local Text Narration, open **Settings** (**Настройки** on first launch) and choose **English**. Return to **Reading** and choose **Open model files**. In the **Qwen3 · VoiceDesign** row, choose **Download**. When the download finishes, return to **Reading**. VoiceDesign and Base take about 9.1 GB of model files. Keep extra disk space for Python and the CUDA packages.
3. Paste `The train leaves at seven.` in the editor and choose **Read aloud**. When the first audio is ready, it plays through the default Windows output. Then try [Export a WAV](#export-a-wav) to keep a copy of the narration.

The installation and synthesis were checked on Windows 11 25H2 with an RTX 5070 Ti. The required free GPU memory depends on the loaded models and what else is running.

## ✨ Features

### Reading

- **Read selected or pasted text.** Use the global shortcut on a selection or paste text into the editor.
- **Stream speech.** Playback can start as soon as the first audio is ready, while Qwen finishes the rest of the text.
- **Queue or replace.** Choose what happens to the current reading when you send a new passage.
- **Edit the queue.** Inspect the passages waiting to play and remove any you want to skip.
- **Control playback.** Pause, resume, or stop and continue with the next queued passage.
- **Adjust speed.** Set playback speed from 0.5× to 2×.
- **Adjust volume.** Change the reader’s own volume from the playback controls.
- **Follow progress.** See completed preparation and synthesis steps. The percentage counts steps.
- **Save WAV.** Export the editor’s text with the applied voice, speed and pitch. Export runs without playing the audio through the speakers.

### Voice

- **Design a narrator.** In VoiceDesign, enter a voice description and preview the result before applying it.
- **Keep a narrator across passages.** Qwen Base reuses prepared voice features for subsequent reads.
- **Use a voice sample.** Import or record a voice you’re authorized to use and enter its transcript.
- **Refine a saved voice.** Add up to eight samples in total and restore the previous version if needed.
- **Save presets.** Reuse a voice and delivery settings without filling in the controls again.
- **Adjust pitch.** Use **Pitch** in the advanced voice settings to change the pitch independently of playback speed.
- **Handle mixed-language text.** Adjust how Russian and English are split into passages. Pronunciation can vary by voice and text.

### Setup

- **Switch interface languages.** Choose English or Russian in **Settings**. The editor text and voice stay in place.
- **Read control descriptions.** Tooltips explain controls such as queue mode, voice settings and WAV export.
- **Choose a theme.** Set a theme in **Settings**, including the dark **Classic** theme shown above.
- **Manage model files.** Use the model library to see what’s installed, download weights or remove them.
- **Keep the reader in the tray.** Configure startup and window closing in **Settings**. Pause or stop from the tray when available.
- **Free GPU memory when idle.** Use **Unload after inactivity** in **Settings**. The default is 15 minutes.
- **Read offline after setup.** The worker synthesizes with model files already on disk.

## 📖 Use cases

<a id="export-a-wav"></a>

### Export a WAV

1. Paste this sample script into the editor.

   ```text
   The spare key is in the blue box.
   ```

2. Choose **Save WAV…** and save as `guest-note.wav`.
3. Wait for **Audio file saved**, then open the file from the folder you chose. With VoiceDesign and the default voice settings, the result is a 24 kHz mono PCM WAV. The exact length depends on the generated speech and speed.

### Listen to a passage in another app

Select a paragraph in an app such as Notepad and press **Ctrl+Alt+Space**. Local Text Narration receives the selection and starts reading. If the source app can’t expose or copy its selection, paste the text into the reader and choose **Read aloud**. Use **New text** to queue the next passage or replace the current one.

## 🛠️ Configuration and help

<details>
<summary>Global shortcut and clipboard</summary>

Change the shortcut in **Settings**. The reader first tries Windows UI Automation. When it falls back to copying, it restores the prior clipboard when possible and preserves a newer copy. Password fields are excluded from capture.

</details>

<details>
<summary>Model files, local data and GPU memory</summary>

Weights go in `models/`. Initial downloads request public files from Hugging Face. The synthesis worker uses local files. Preferences, presets, voice recordings and the local log are in `data/`. Temporary synthesis audio goes in `data/audio/`. Exported WAV files go to the location you choose.

If you read often, turn on preloading in **Settings**. For occasional use, shorten the unload timer to release model weights sooner. To stop the application and its CUDA worker, use the tray’s exit command.

</details>

<details>
<summary>Voice samples and mixed-language speech</summary>

For Qwen Base, use a clear recording and enter exactly what was said. Refinement updates the saved voice features. You can preview and restore the previous version. In **Voice settings**, expand **Advanced settings and presets**. Set **Mixed-language text** to **Split Russian and English** and apply the voice. For `Проверьте gate number перед выездом.`, Qwen synthesizes the English words as a separate fragment with the same narrator.

</details>

Read the [accessibility notes](ACCESSIBILITY.md#english) for keyboard controls and known limitations.

## Credits and license

Local Text Narration by LuterForge is by Alexandr Luter. It used [LocalText2Voice](https://github.com/estebanstifli/LocalText2Voice) as an architectural reference. See [Third-party components](THIRD_PARTY.md) for model and dependency licenses. The application source has no separate license file.
