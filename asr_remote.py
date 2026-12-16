import io
import logging
import struct
import time
import wave

import httpx
import numpy as np

log = logging.getLogger("LiveTranslate.ASR.Remote")


class RemoteASREngine:
    """Speech-to-text via native PCM or OpenAI-compatible ASR.

    A full /v1/audio/transcriptions URL selects the OpenAI protocol.
    A server base URL retains the legacy PCM protocol.
    Implements the same interface as ASREngine for drop-in replacement.
    """

    def __init__(self, server_url="http://127.0.0.1:8765", timeout=30.0):
        server_url = server_url.strip().rstrip("/")
        suffix = "/v1/audio/transcriptions"
        self._openai = server_url.endswith(suffix)
        base_url = server_url[:-len(suffix)] if self._openai else server_url
        self._url = server_url if self._openai else base_url + "/transcribe"
        self._health_url = base_url + "/health"
        self._model = None
        # trust_env=False bypasses the system / HTTP(S)_PROXY: the URL points
        # straight at a LAN/localhost server, and routing localhost through a proxy
        # returns a non-JSON error page instead of connecting. Bound the connect
        # phase so an unreachable host fails fast rather than blocking the load dialog.
        self._client = httpx.Client(
            timeout=httpx.Timeout(timeout, connect=5.0), trust_env=False
        )
        self.language = None

        # Verify the server is reachable and speaks our protocol.
        try:
            r = self._client.get(self._health_url)
            r.raise_for_status()
            info = r.json()
            if self._openai:
                r = self._client.get(base_url + "/v1/models")
                r.raise_for_status()
                models = r.json().get("data", [])
                if len(models) != 1 or not models[0].get("id"):
                    raise ValueError("Expected one loaded ASR model at /v1/models")
                self._model = models[0]["id"]
        except Exception as e:
            self._client.close()
            raise ConnectionError(
                f"Cannot reach remote ASR server at {server_url}: {e}. "
                f"Make sure the ASR server is running and the URL is correct."
            ) from e
        self.server_info = info
        log.info(f"Connected to remote ASR server: {info}")

    # --- ASRClient-compatible shim ----------------------------------------
    # The pipeline drives the active ASR backend through the ASRClient interface
    # (a worker-process proxy). RemoteASREngine runs in-process, so it presents the
    # same surface to slot into _switch_asr_engine / _run_asr / _mem_snapshot etc.

    @property
    def status(self) -> str:
        return "ready"

    @property
    def pid(self):
        # No worker process; a None pid makes the memory monitor and worker-recycle
        # logic skip this engine.
        return None

    def shutdown(self):
        self.unload()

    def terminate(self):
        self.unload()

    def set_input_padding(self, pad_seconds):
        pass

    def set_language(self, language: str):
        old = self.language
        self.language = language if language != "auto" else None
        log.info(f"Remote ASR language: {old} -> {self.language}")

    def to_device(self, device: str):
        # Remote server handles device management
        log.info(f"Remote ASR ignores device change (server-side): {device}")
        return True

    def unload(self):
        self._client.close()
        log.info("Remote ASR connection closed")

    def transcribe(
        self, audio: np.ndarray, word_timestamps: bool = False, **kwargs
    ) -> dict | None:
        """Send audio to remote server and return transcription."""
        if audio.dtype != np.float32:
            audio = audio.astype(np.float32)

        language = self.language
        started = time.perf_counter()
        try:
            if self._openai:
                # Convert the pipeline's mono 16 kHz float PCM to PCM16 WAV.
                pcm = np.clip(audio, -1.0, 1.0)
                pcm = np.clip(np.rint(pcm * 32768.0), -32768, 32767).astype("<i2")
                buf = io.BytesIO()
                with wave.open(buf, "wb") as wav:
                    wav.setnchannels(1)
                    wav.setsampwidth(2)
                    wav.setframerate(16000)
                    wav.writeframes(pcm.tobytes())
                fields = {
                    "model": self._model,
                    "temperature": "0",
                    "response_format": "json",
                }
                if language:
                    fields["language"] = language
                r = self._client.post(
                    self._url, data=fields,
                    files={"file": ("audio.wav", buf.getvalue(), "audio/wav")},
                )
            else:
                # [lang_len: uint32][language: bytes][audio: float32 bytes]
                lang_str = (language or "").encode("utf-8")
                header = struct.pack("<I", len(lang_str)) + lang_str
                r = self._client.post(self._url, content=header + audio.tobytes())
            r.raise_for_status()
            data = r.json()
        except Exception as e:
            log.error(f"Remote ASR request failed: {e}")
            return None

        text = data.get("text")
        if not text:
            return None

        elapsed = data.get("elapsed", time.perf_counter() - started)
        log.debug(f"Remote ASR: {elapsed:.2f}s -> {text[:60]}")

        # llama.cpp does not return detected language in its transcript JSON.
        # Use the explicitly requested language so the pipeline filter works.
        # In auto mode, report unknown rather than fabricate a detected language.
        detected_lang = data.get("language") or (
            language if self._openai and language else "unknown"
        )
        return {
            "text": text,
            "language": detected_lang,
            "language_name": detected_lang,
        }
