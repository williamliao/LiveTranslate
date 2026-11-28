import argparse
from pathlib import Path
import yaml
import struct
import time
import numpy as np

from fastapi import Request
from threading import Lock
from starlette.concurrency import run_in_threadpool

asr_lock = Lock()

import os
import tempfile

import torch
from fastapi import FastAPI, UploadFile, File, Form, HTTPException
from qwen_asr import Qwen3ASRModel
import subprocess

app = FastAPI()

BASE = Path(__file__).resolve().parent
parser = argparse.ArgumentParser()
parser.add_argument("--config", type=Path, default=BASE / "config.yaml")
args = parser.parse_args()
config = yaml.safe_load(args.config.read_text(encoding="utf-8"))
m = config["model"]
settings = config["asr"]
model_name = m["name"]
model_id = model_name.rsplit("/", 1)[-1]
device = m["device"]
if device.startswith("cuda") and not torch.cuda.is_available():
    raise RuntimeError("CUDA unavailable in selected Python environment")
kwargs = dict(dtype=getattr(torch, m["dtype"]), device_map=device,
              max_inference_batch_size=1, max_new_tokens=int(m["max_new_tokens"]))
if m.get("attention"):
    kwargs["attn_implementation"] = m["attention"]
print(f"Loading {model_name} on {device}...")
asr_model = Qwen3ASRModel.from_pretrained(model_name, **kwargs)
if settings.get("warmup", True):
    sample = settings.get("warmup_audio")
    audio = str((args.config.resolve().parent / sample).resolve()) if sample else (np.zeros(16000, dtype=np.float32), 16000)
    start = time.perf_counter()
    asr_model.transcribe(audio=audio, language="Japanese")
    print(f"Warmup complete: {time.perf_counter()-start:.2f}s")
print("Qwen3-ASR ready.")


LANGUAGE_MAP = {
    "ja": "Japanese",
    "zh": "Chinese",
    "it": "Italian", "pt": "Portuguese", "ar": "Arabic",
    "id": "Indonesian", "vi": "Vietnamese", "th": "Thai",
    "tr": "Turkish", "hi": "Hindi", "ms": "Malay",
    "nl": "Dutch", "sv": "Swedish", "da": "Danish",
    "fi": "Finnish", "pl": "Polish", "cs": "Czech",
    "el": "Greek", "ro": "Romanian", "hu": "Hungarian",
    "fa": "Persian", "fil": "Filipino", "mk": "Macedonian",
    "en": "English",
    "ko": "Korean",
    "de": "German",
    "fr": "French",
    "es": "Spanish",
    "ru": "Russian",
}

LANGUAGE_REVERSE = {
    v.lower(): k for k, v in LANGUAGE_MAP.items()
}

def infer(kwargs):
    with asr_lock:
        start = time.perf_counter()
        results = asr_model.transcribe(**kwargs)
        return results, time.perf_counter() - start


@app.get("/health")
def health():
    return {
        "status": "ok",
        "model": model_id,
        "device": device,
        "backend": "qwen-asr",
    }


@app.post("/transcribe")
async def livetranslate_transcribe(request: Request):
    payload = await request.body()

    if len(payload) < 4:
        raise HTTPException(400, "Invalid audio payload")

    lang_len = struct.unpack_from("<I", payload, 0)[0]

    if lang_len > 64 or len(payload) < 4 + lang_len:
        raise HTTPException(400, "Invalid language header")

    try:
        language = payload[4:4 + lang_len].decode("utf-8")
    except UnicodeDecodeError:
        raise HTTPException(400, "Invalid language encoding")

    audio_bytes = payload[4 + lang_len:]

    if not audio_bytes or len(audio_bytes) % 4:
        raise HTTPException(400, "Invalid PCM audio")

    audio = np.frombuffer(
        audio_bytes,
        dtype="<f4",
    ).copy()

    kwargs = {
        "audio": (audio, 16000),
        "context": settings.get("context", ""),
    }

    if not np.isfinite(audio).all():
        raise HTTPException(400, "Non-finite PCM samples")
    if language and language != "auto":
        kwargs["language"] = LANGUAGE_MAP.get(
            language, language
        )

    results, elapsed = await run_in_threadpool(infer, kwargs)

    if not results:
        return {
            "text": "",
            "language": language or "unknown",
            "elapsed": elapsed,
        }

    text = (results[0].text or "").strip()
    detected = getattr(results[0], "language", "") or ""

    detected_code = (
        language
        if language and language != "auto"
        else LANGUAGE_REVERSE.get(
            detected.lower(), detected.lower() or "unknown"
        )
    )

    print(
        f"[LiveTranslate ASR] "
        f"[{detected_code}] "
        f"({elapsed * 1000:.0f}ms): {text}"
    )

    return {
        "text": text,
        "language": detected_code,
        "elapsed": elapsed,
    }

@app.get("/v1/models")
def models():
    return {
        "object": "list",
        "data": [
            {
                "id": model_id,
                "object": "model",
                "owned_by": "local",
            }
        ],
    }


@app.post("/v1/audio/transcriptions")
async def transcriptions(
    file: UploadFile = File(...),
    model: str | None = Form(None),
    language: str | None = Form(None),
    prompt: str | None = Form(None),
    response_format: str = Form("json"),
    temperature: float = Form(0),
):
    if model and model not in (model_id, model_name):
        raise HTTPException(400, "Requested model is not loaded")
    if response_format != "json":
        raise HTTPException(400, "Only json response_format is supported")
    raw_suffix = os.path.splitext(file.filename or "")[1]

    if not raw_suffix:
        raw_suffix = ".webm"

    raw_data = await file.read()

    print(
        f"[UPLOAD] filename={file.filename} "
        f"content_type={file.content_type} "
        f"size={len(raw_data)} bytes"
    )

    with tempfile.TemporaryDirectory() as td:
        raw_path = os.path.join(td, "source" + raw_suffix)
        wav_path = os.path.join(td, "normalized.wav")

        with open(raw_path, "wb") as f:
            f.write(raw_data)

        # AIRI 傳來什麼格式都先轉成 Qwen 比較穩的 WAV
        cmd = [
            "ffmpeg",
            "-y",
            "-hide_banner",
            "-loglevel", "error",
            "-i", raw_path,
            "-ac", "1",
            "-ar", "16000",
            "-c:a", "pcm_s16le",
            wav_path,
        ]

        p = await run_in_threadpool(
            subprocess.run, cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )

        if p.returncode != 0:
            print("[FFMPEG ERROR]", p.stderr)
            raise HTTPException(
                status_code=400,
                detail="Failed to decode uploaded audio",
            )

        wav_size = os.path.getsize(wav_path)

        print(f"[WAV] converted size={wav_size} bytes")

        kwargs = {
            "audio": wav_path,
        }

        if language:
            language_map = {
                "zh": "Chinese",
                "zh-CN": "Chinese",
                "zh-TW": "Chinese",
                "ja": "Japanese",
                "en": "English",
            }

            kwargs["language"] = language_map.get(
                language,
                language,
            )

        results, _ = await run_in_threadpool(infer, kwargs)

        text = ""
        detected_language = ""

        if results:
            text = (results[0].text or "").strip()
            detected_language = getattr(
                results[0],
                "language",
                "",
            )

        print(
            f"[ASR] language={detected_language} "
            f"text={text!r}"
        )

        return {
            "text": text
        }


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(
        app,
        host=config["server"]["host"],
        port=int(config["server"]["port"]),
    )