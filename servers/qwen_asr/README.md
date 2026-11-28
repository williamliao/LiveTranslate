# Qwen3-ASR remote server

Independent Python environment; do not install these dependencies into LiveTranslate's environment. Default bind is loopback only. No authentication is implemented; do not expose to untrusted networks.

## Existing Windows environment

```powershell
cd servers/qwen_asr
.\start.bat E:\git\qwen-asr\venv\Scripts\python.exe
```

Or run `install.bat` for a new Python 3.12 environment, install a compatible CUDA PyTorch build separately, and set `model.attention` to null unless compatible Flash Attention is installed. FFmpeg on PATH is required only for multipart audio uploads. Check GPU IDs before selecting `model.device`. Model weights are downloaded or reused by the SDK.

Change `model.name` to `Qwen/Qwen3-ASR-0.6B` for the smaller model. Restart after changing YAML. Context is empty by default because it may be echoed as a transcript. Warmup uses one second of silence by default; set `warmup_audio` to a short Japanese WAV for a more representative warmup (silence may not exercise full decoding). Disable warmup if necessary.

In LiveTranslate select Remote ASR, URL `http://127.0.0.1:8788`, language `ja` for Japanese or `auto` for detection. Do not append `/v1`. Stop any previous server on port 8788 first.

- GET `/health`: status, backend, model, device.
- POST `/transcribe`: little-endian uint32 language byte length, UTF-8 language, float32 mono PCM at 16 kHz; returns text, language, elapsed seconds.
- GET `/v1/models`: loaded model.
- POST `/v1/audio/transcriptions`: multipart file, optional model and language; JSON text response only. Prompt and temperature are accepted for compatibility but ignored.

Both endpoints serialize model inference with a shared lock. Server timing excludes lock queue time and HTTP transfer. The model is loaded before Uvicorn starts. No live GPU validation is implied by this package.
