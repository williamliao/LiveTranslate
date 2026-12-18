"""Best-effort, non-committing preview on the existing single ASR thread."""
import logging
import queue
import time
from realtime1_provider import capture_key

log = logging.getLogger('LiveTranslate.Realtime1Preview')
MIN_INTERVAL = 1.5
MAX_AGE = .35
MAX_SAMPLES = 16000 * 8


def invalidate(app):
    app._asr_preview.clear()
    app._last_interim_samples = 0
    app._last_interim_check_time = 0.0


def schedule(app, expected_key=None):
    if not app._running or app._paused or not app._incremental_enabled or not app._rt1.bilingual:
        if app._last_interim_samples:
            invalidate(app)
        return
    if not app._vad._is_speaking:
        if app._last_interim_samples:
            invalidate(app)
        return
    if app._rt1.preview_blocked() or not app._asr_queue.empty():
        return
    key = capture_key(app)
    if key is None or (expected_key is not None and key != expected_key) or app._audio.wanted() is not None:
        return
    now = time.monotonic()
    interval = max(MIN_INTERVAL, app._interim_interval)
    with app._vad_lock:
        if app._paused or capture_key(app) != key:
            return
        samples = app._vad._speech_samples
        if samples < app._last_interim_samples:
            app._last_interim_samples = 0
        if samples < interval * 16000 or samples - app._last_interim_samples < interval * 16000 or now - app._last_interim_check_time < interval:
            return
        peek = app._vad.peek_buffer()
        if peek is None:
            return
        audio = peek[0][-MAX_SAMPLES:].copy()
    ticket = app._asr_preview.ticket()
    try:
        app._asr_queue.put_nowait(('rt1_preview', audio, now, key, ticket))
    except queue.Full:
        return
    app._last_interim_samples = samples
    app._last_interim_check_time = now


def run_preview(app, item):
    _, audio, queued, key, ticket = item
    age = time.monotonic() - queued
    app._latency.record('rt1_preview_queue', max(0, age * 1000))
    def valid():
        return (app._running and not app._paused and app._incremental_enabled
                and capture_key(app) == key and app._audio.wanted() is None
                and app._asr_preview.ticket() == ticket and app._asr_queue.empty())
    if age > MAX_AGE:
        app._latency.preview_skip("stale_queue")
        return
    if not valid():
        app._latency.preview_skip("stale_or_busy")
        return
    if app._rt1.preview_blocked():
        app._latency.preview_skip("cooldown")
        return
    started = time.perf_counter()
    try:
        hints, revision = app._rt1.glossary_hints.build(app, key, preview=True)
        result = app._rt1.translate(audio, preview=True, hints=hints)
    except (ValueError, TypeError):
        app._latency.preview_skip("invalid_audio")
        return
    finally:
        app._latency.record('rt1_preview_call', (time.perf_counter() - started) * 1000)
    if not result:
        app._latency.preview_skip(app._rt1.last_reason or "unknown")
    elif not valid():
        app._latency.preview_skip("stale_session")
    else:
        text, _, pt, ct = result
        # No transcript, final segment ID, or legacy translation request.
        if app._asr_preview.show(ticket, text, publisher=lambda *args: app._browser.publish_rt1(key, *args)):
            app._rt1.glossary_hints.remember(key, revision, text)
