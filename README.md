# LiveTranslate — Glossary Fork

**English** | [中文（上游文件）](README_zh.md)

Real-time audio translation for Windows, based on [TheDeathDragon/LiveTranslate](https://github.com/TheDeathDragon/LiveTranslate). This fork focuses on Japanese livestreams, VTubers, anime and gaming content, with customizable terminology for Traditional Chinese (Taiwan) translation and support for private HTTPS API gateways.

Captures system audio (WASAPI loopback) and optional microphone input, runs ASR, translates via an LLM API, and displays results in a transparent overlay. Works with videos, livestreams and voice chat without player modifications.

![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-blue)
![Windows](https://img.shields.io/badge/Platform-Windows-0078d4)
![License](https://img.shields.io/badge/License-MIT-green)

> **Branch:** The enhancements described below belong to the `glossary` branch. The `main` branch is intended to track upstream. This is an independent fork, not an official upstream release.

## Fork enhancements

- **External JSON glossary:** Define preferred translations and aliases without editing Python code.
- **Dynamic terminology matching:** Inject only matching source terms into the LLM prompt, with Unicode normalization and a configurable match limit.
- **Optional ASR hotwords:** Integrate hotwords with Fun-ASR-Nano and faster-whisper. Disabled in the supplied configuration because unrelated hotwords can bias recognition.
- **VTuber example glossary:** 84 initial terminology mappings for Japanese livestreams, including names, nicknames and community vocabulary.
- **System CA support:** Use `truststore` for Windows-trusted private HTTPS certificates, including self-hosted OpenAI-compatible gateways such as Bifrost, without disabling TLS verification.

The glossary is a prompt-based aid, not a guarantee of exact output. It cannot reliably repair incorrectly recognized speech. Select `zh-TW` for Traditional Chinese (Taiwan), `zh-CN` for Simplified Chinese, or `zh` for the legacy Chinese target. These regional variants are translation-only.

## Screenshot

![LiveTranslate (upstream screenshot)](screenshot/en.png)

## Video

[![Install & Demo (upstream)](https://img.shields.io/badge/Bilibili-Install%20%26%20Demo-00A1D6?logo=bilibili)](https://www.bilibili.com/video/BV1K2Awz6Euw)

## Features

- **Real-time pipeline:** System audio → VAD → ASR → LLM translation → overlay
- **Multiple ASR engines:** faster-whisper, SenseVoice, FunASR Nano, Anime-Whisper
- **Remote ASR:** Offload speech recognition over HTTP — see [REMOTE_ASR.md](REMOTE_ASR.md)
- **OpenAI-compatible APIs:** Local or hosted translation models, including llama.cpp, Ollama and vLLM
- **Streaming translation display:** Incremental translation output
- **Per-model settings:** Streaming, structured output (JSON), context history and thinking controls
- **Microphone mix-in:** Optionally mix microphone input with system audio
- **Low-latency VAD:** 32 ms chunks and Silero VAD with adaptive silence detection
- **Transparent overlay:** Always-on-top, click-through, draggable, 14 color themes
- **CUDA acceleration:** GPU-accelerated ASR inference
- **Automatic model management:** Setup wizard, ModelScope and HuggingFace sources
- **Built-in benchmark:** Compare translation model speed and quality

## Requirements

- **OS:** Windows 10/11
- **Python:** 3.10–3.12, as documented upstream
- **GPU:** NVIDIA recommended; use a compatible PyTorch CUDA build for your GPU
- **Network:** Access to an OpenAI-compatible translation API and model downloads as needed
- **Additional fork dependency:** `truststore` (required by the current entry point)

## Quick start

### Install this fork from source

After the `glossary` branch has been published:

```powershell
git clone -b glossary https://github.com/williamliao/LiveTranslate.git
cd LiveTranslate
```

Run `install.bat` to set up the virtual environment and dependencies. The upstream installer detects Python and GPU configuration and offers CUDA or CPU PyTorch builds.

`truststore` is now declared in `requirements.txt`. If updating an existing environment and the dependency is missing, install it before launching:

```powershell
uv pip install --python .\.venv\Scripts\python.exe truststore
```

If the virtual environment has pip, the equivalent command is:

```powershell
.\.venv\Scripts\python.exe -m pip install truststore
```

Run `start.bat` to launch. If updating dependencies, verify that `truststore` remains installed and that the PyTorch packages remain compatible.

### Upstream portable build

The original portable build is available from [upstream Releases](https://github.com/TheDeathDragon/LiveTranslate/releases). It does not include this fork's changes unless separately rebuilt from the fork. No fork-specific portable build is documented here.

<details>
<summary>Manual installation and Blackwell troubleshooting</summary>

Create a virtual environment if needed:

```powershell
python -m venv .venv
```

Select a compatible PyTorch build using the [official installation instructions](https://pytorch.org/get-started/locally/). Install the project dependencies from `requirements.txt` and install `truststore` as described above. If using a uv-managed environment, use `uv pip` with the explicit virtual-environment Python path instead of assuming pip is installed.

The following combination was used successfully in the maintainer's Windows RTX 50-series environment:

| Package | Version |
|---|---|
| torch | `2.11.0+cu130` |
| torchaudio | `2.11.0+cu130` |
| torchvision | `0.26.0+cu130` |

This is a tested local combination, not a universal minimum or a claim that other versions are unsupported. Keep the three packages compatible; mixing builds can cause `libtorchaudio.pyd` loading errors, missing `torchvision::nms`, or CUDA kernel errors.

For an existing uv-managed environment requiring this exact combination:

```powershell
uv pip install --python .\.venv\Scripts\python.exe --reinstall torch==2.11.0+cu130 torchaudio==2.11.0+cu130 torchvision==0.26.0+cu130 --index-url https://download.pytorch.org/whl/cu130
```

Verify imports and dependencies before launching:

```powershell
.\.venv\Scripts\python.exe -c "import torch, torchaudio, torchvision; print(torch.__version__, torchaudio.__version__, torchvision.__version__); print(torch.cuda.get_arch_list())"
uv pip check --python .\.venv\Scripts\python.exe
```

</details>

## First launch

1. Complete the setup wizard and select the model download source and cache location.
2. Allow the required VAD and ASR models to download.
3. Configure the translation API and select the desired ASR engine.
4. For Japanese livestreams, set the ASR language hint to `ja` rather than `auto` where appropriate.

## Translation API

In Settings → Translation, configure an OpenAI-compatible endpoint:

| Parameter | Example |
|---|---|
| API Base | `http://127.0.0.1:8080/v1` or `https://bifrost.example.lan/v1` |
| API Key | Your API key (if required) |
| Model | Model ID exposed by your backend |
| Proxy | `none`, `system` or custom URL |

The example endpoints are placeholders; use your own server address, port and model ID. Do not commit personal API keys or local settings.

For Taiwan Traditional Chinese subtitles, add the following instruction to your translation system prompt:

```text
Always output Traditional Chinese as used in Taiwan (zh-TW).
Use natural Taiwanese terminology and preserve the speaker's tone.
Follow supplied glossary mappings when applicable.
Output only the translation. Do not invent missing information.
```

## Custom glossary

Configure the glossary in `config.yaml`:

```yaml
glossary:
  enabled: true
  directory: glossary
  active: [example.json]
  target_languages: [zh, zh-TW]

  asr:
    enabled: false
    max_hotwords: 0

  translation:
    enabled: true
    max_matches: 10
```

Create UTF-8 JSON files inside `glossary/`. Each file uses the following structure:

```json
{
  "terms": [
    {
      "source": "ぺこちゃん",
      "target": "佩克拉",
      "aliases": ["ペコちゃん"]
    },
    {
      "source": "みこち",
      "target": "Miko",
      "aliases": ["ミコち"]
    }
  ]
}
```

The supplied [example.json](glossary/example.json) is a starting point, not an authoritative list of official translations. Customize it to match your preferences. Additional files can be enabled with `active: [example.json, custom.json]`. Restart LiveTranslate after editing the configuration or files.

The current implementation matches Japanese source text (`ja`) and applies translation terminology only for configured target language codes. It normalizes text and matches source terms or aliases by substring. Only matching entries, up to `max_matches`, are injected into the translation prompt. Aliases are not fuzzy acoustic matching, and the model may still ignore instructions.

### ASR hotwords

Keep ASR hotwords disabled for general livestream translation. In preliminary use, broad VTuber hotword lists appeared to bias recognition toward unrelated names. This observation was not a controlled benchmark; even a small list can introduce errors.

To experiment, enable `asr.enabled` and set a positive `max_hotwords`. Use a narrowly scoped glossary and compare the same audio with and without hotwords. Fun-ASR-Nano and faster-whisper have integration paths; SenseVoice does not have hotword integration in this fork. ASR and translation currently share the active glossary files, but their features can be enabled independently.

### System CA certificates

This fork initializes `truststore` before importing HTTP clients. On Windows, this enables HTTPS verification using system-trusted certificates, including a private CA that has already been installed and trusted in Windows.

Example connectivity check from the application environment (replace the hostname):

```powershell
.\.venv\Scripts\python.exe -c "import truststore; truststore.inject_into_ssl(); import httpx; print(httpx.get('https://bifrost.example.lan/v1/models').status_code)"
```

An HTTP response indicates that the TLS connection succeeded; authentication and model routing must still be checked separately. Do not disable certificate verification. `main.py` imports `truststore` unconditionally; install the dependencies from `requirements.txt` when recreating the environment.

### Application identity and gateway metadata (V1.1)

Optional headers in `config.yaml` are applied to the live translation client, including streaming requests and model switches:

```yaml
translation:
  headers:
    User-Agent: "LiveTranslate-Glossary/1.1"
    x-bf-lh-app: "LiveTranslate"
    x-bf-lh-task: "Translation"
```

Merge this into the existing `translation` section rather than replacing it. Restart after editing. Remove the `x-bf-lh-*` entries if the gateway does not use Bifrost logging headers. Authentication remains managed by the OpenAI SDK. Benchmark and model-discovery requests may use separate clients.

## Qwen3-ASR remote backend (V1.2)

An optional independent [Qwen3-ASR server](servers/qwen_asr/README.md) supports both LiveTranslate raw PCM and OpenAI-style multipart transcription. It reuses the existing Remote ASR protocol without adding dependencies to the main environment. Context is disabled by default.

## V1.3: ordered translation, glossary and ASR metrics

- Main subtitle jobs run FIFO on a dedicated single-worker executor. Extra-language requests retain their independent parallel pool. Slow requests can increase queued subtitle delay; ASR itself remains independent.
- Glossary matching prefers longer non-overlapping normalized spans and canonical names on ties. Separate occurrences remain eligible. ASR hotwords are unchanged.
- History skips explicitly incomplete or malformed JSON completions and clears on target-language changes. Historical translations remain fallible. Optional `translation.history_mode: source_only` (default `paired`) removes translated history from the prompt. Restart after editing. Unknown finish reasons are not cached; missing finish reasons are accepted for compatibility.
- Every 20 completed ASR calls, the log reports a rolling 100-call mean, nearest-rank P95, aggregate real-time factor (client elapsed / audio duration), no-result count and cumulative raised errors, grouped by engine type. Empty results may include remote transport failures; this is not GPU-only timing.
- Optional Qwen3-ASR context remains disabled. No change to the remote wire protocol, model, or Python environment.

## V1.4: Japanese glossary normalization and live reload

- Translation matching now treats ordinary hiragana and katakana as equivalent by default (NFKC + casefold + kana folding), while preserving configured target spellings.
- Honorific variants (`ちゃん`, `さん`, `先輩`) are derived only from already-declared suffixed terms; no bare nickname is automatically generated. Set `honorifics: false` on a JSON term to opt out.
- Exact declared aliases take priority over derived aliases. Ambiguous aliases with different targets are logged and skipped.
- Active JSON files are checked at most once per second during matching. A failed reload retains the last valid snapshot. Editing YAML, changing the active file list, or updating a running ASR worker's hotwords still requires restart/reinitialization.
- Optional experimental kana substitution matching is disabled by default. It requires both `fuzzy_kana: true` and `fuzzy: true` on an individual JSON term. It only considers complete kana runs of at least five characters and one substitution, never insertion/deletion or acoustic similarity. Exact hits take priority. Do not enable broadly.

Optional settings (merge into the existing `glossary.translation` mapping):

```yaml
    kana_equivalence: true
    expand_honorifics: true
    auto_reload: true
    fuzzy_kana: false
```

The existing glossary JSON schema and target languages remain supported. The generated variants and fuzzy matches are never sent as ASR hotwords. No new dependencies are required.

## Architecture

```text
Audio (WASAPI 32 ms) → VAD (Silero) → ASR → LLM translation → Overlay
        ↑ optional mic mix-in          ↑         ↑
                                      optional  matching
                                      hotwords  terminology
                                           \    /
                                            Glossary
```

```text
main.py                 Entry point & pipeline
├── audio_capture.py    WASAPI loopback + mic mix-in
├── vad_processor.py    Silero VAD
├── asr_client.py       ASR subprocess client
├── asr_worker.py       ASR subprocess worker
├── asr_engine.py       faster-whisper backend
├── asr_funasr.py       Unified FunASR model selector
├── asr_sensevoice.py   SenseVoice backend
├── asr_funasr_nano.py  FunASR Nano backend
├── asr_anime_whisper.py Anime-Whisper backend
├── asr_remote.py       Remote ASR client
├── translator.py       OpenAI-compatible translation client
├── glossary.py         External glossary manager (fork)
├── glossary/           JSON terminology files (fork)
├── model_manager.py    Model download & cache
├── subtitle_overlay.py PyQt6 overlay
├── control_panel.py    Settings UI
├── dialogs.py          Wizard, download & model config dialogs
└── benchmark.py        Translation benchmark
```

## Development status

- [x] External JSON glossary and matching aliases for translation
- [x] Dynamic terminology injection
- [x] Optional ASR hotword integration
- [x] Windows system CA support
- [x] Dedicated Traditional Chinese (Taiwan) target language option
- [x] Configurable HTTP headers for translation requests
- [ ] Independent ASR and translation glossary files
- [ ] Glossary management UI
- [ ] Controlled ASR and translation quality/latency benchmarks
- [x] Declare `truststore` in the project's dependency manifest

## Changelog

For upstream changes, see [English Changelog](i18n/CHANGELOG_en.md) | [中文更新日志](i18n/CHANGELOG_zh.md). Fork-specific changes are tracked in the `glossary` branch commit history.

## Acknowledgements

This fork builds on [TheDeathDragon/LiveTranslate](https://github.com/TheDeathDragon/LiveTranslate). Credit for the original application and architecture belongs to the upstream author and contributors.

- [faster-whisper](https://github.com/SYSTRAN/faster-whisper) — Whisper inference via CTranslate2
- [FunASR](https://github.com/modelscope/FunASR) — SenseVoice / Fun-ASR-Nano
- [Anime-Whisper](https://huggingface.co/litagin/anime-whisper) — Japanese anime/galgame ASR
- [Silero VAD](https://github.com/snakers4/silero-vad) — Voice activity detection
- [truststore](https://github.com/sethmlarson/truststore) — Native system trust stores for Python

## Upstream star history

[![Upstream Star History](https://api.star-history.com/svg?repos=TheDeathDragon/LiveTranslate&type=Date)](https://www.star-history.com/#TheDeathDragon/LiveTranslate&Date)

## License

[MIT License](LICENSE)
