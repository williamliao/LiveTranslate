"""Opt-in, loopback-only Japanese audio -> Taiwanese Traditional Chinese."""
import base64
import http.client
import io
import json
import logging
import math
import os
import time
import wave

import numpy as np

log = logging.getLogger('LiveTranslate.Realtime1')
MODEL = 'Realtime1-Mini-Thinker-Q4_K_M'
PROMPT = 'Translate the Japanese audio directly into Traditional Chinese as used in Taiwan. Output only the translation.'
MAX_SECONDS = 60
MAX_QUEUE_AGE = 3.0


def enabled():
    return os.environ.get('LT_REALTIME1', '').strip() == '1'


def wav_bytes(audio):
    a = np.asarray(audio, dtype=np.float32)
    if a.ndim != 1 or not 0 < len(a) <= 16000 * MAX_SECONDS:
        raise ValueError('Expected nonempty 16 kHz mono audio (maximum 60 seconds)')
    if not np.isfinite(a).all():
        raise ValueError('Non-finite audio')
    pcm = np.rint(np.clip(a, -1, 32767/32768) * 32768).astype('<i2')
    out = io.BytesIO()
    with wave.open(out, 'wb') as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(16000)
        w.writeframes(pcm.tobytes())
    return out.getvalue()


def request_body(audio):
    return dict(model=MODEL, messages=[{'role':'user','content':[
        {'type':'input_audio','input_audio':{'data':base64.b64encode(wav_bytes(audio)).decode('ascii'),'format':'wav'}},
        {'type':'text','text':PROMPT}]}], temperature=0, max_tokens=512,
        stream=False, cache_prompt=False, chat_template_kwargs={'enable_thinking':False})


class RealtimeError(Exception):
    def __init__(self, code):
        self.code = code
        super().__init__(str(code))


def parse_response(data):
    try:
        obj = json.loads(data)
        choice = obj['choices'][0]
        if choice.get('finish_reason') not in (None, 'stop'):
            raise RealtimeError('incomplete completion')
        text = choice['message']['content']
        if not isinstance(text, str):
            raise RealtimeError('invalid content')
        usage = obj.get('usage') or {}
        return text.strip(), int(usage.get('prompt_tokens') or 0), int(usage.get('completion_tokens') or 0)
    except (TypeError, KeyError, IndexError, ValueError, AttributeError) as exc:
        raise RealtimeError('invalid response') from exc


class Realtime1Provider:
    def __init__(self, clock=time.monotonic, port=18010, timeout=10):
        self.clock = clock
        self.port = port  # fixed production port; override only for local tests
        self.timeout = timeout
        self.until = 0.0
        self.failures = 0

    def blocked(self):
        return self.clock() < self.until

    def _failure(self, code):
        self.failures += 1
        delay = min(60, 5 * 2 ** min(4, self.failures - 1))
        self.until = self.clock() + delay
        log.warning('Realtime1 unavailable (%s); new-segment probe after %ss', code, delay)

    def translate(self, audio):
        if self.blocked():
            return None
        body = json.dumps(request_body(audio), ensure_ascii=False).encode('utf-8')
        headers = {'Content-Type':'application/json', 'Accept':'application/json'}
        key = os.environ.get('LT_REALTIME1_API_KEY', '')
        if key:
            headers['Authorization'] = 'Bearer ' + key
        # No proxy, redirects, retries, model loading, or other destinations.
        conn = http.client.HTTPConnection('127.0.0.1', self.port, timeout=self.timeout)
        try:
            conn.request('POST','/v1/chat/completions',body=body,headers=headers)
            with conn.getresponse() as response:
                if response.status != 200:
                    raise RealtimeError('HTTP ' + str(response.status))
                raw = response.read(1024*1024+1)
                if len(raw)>1024*1024:
                    raise RealtimeError('response too large')
            result = parse_response(raw)
        except RealtimeError as exc:
            self._failure(exc.code)
            return None
        except (OSError, http.client.HTTPException, ValueError) as exc:
            self._failure(type(exc).__name__)
            return None
        finally:
            conn.close()
        if self.failures:
            log.info('Realtime1 service recovered')
        self.failures = 0
        self.until = 0.0
        return result


def capture_key(app):
    """Snapshot capture identity and pause generation, not the audio itself."""
    if app._audio.mode:
        session = app._audio.browser.profile_session()
        return ('browser', session, app._rt1_generation) if session else None
    return ('wasapi', id(app._audio.desktop), app._rt1_generation)


def direct_segment(app, audio, queued=None, key=None):
    if not app._running or app._paused:
        return
    current = capture_key(app)
    if current is None or (key is not None and key != current) or app._audio.wanted() is not None:
        app._latency.skip()
        return
    if queued is not None:
        age = time.monotonic() - queued
        app._latency.record('rt1_queue', max(0, age * 1000))
        if age > MAX_QUEUE_AGE:
            app._latency.skip()
            return
    if app._rt1.blocked():
        app._latency.skip()
        return
    started = time.perf_counter()
    try:
        result = app._rt1.translate(audio)
    except (ValueError, TypeError) as exc:
        log.warning('Realtime1 rejected audio: %s', type(exc).__name__)
        app._latency.skip()
        return
    ms = (time.perf_counter() - started) * 1000
    app._latency.record('rt1_call', ms)
    if result is None:
        app._latency.skip()
        return
    text, pt, ct = result
    if not text or not any(c.isalnum() for c in text):
        return
    # Don't publish a result from a closed tab, a paused session or a pending switch.
    if not app._running or app._paused or capture_key(app) != current or app._audio.wanted() is not None:
        app._latency.skip()
        return
    from datetime import datetime
    app._msg_id += 1
    msg_id = app._msg_id
    timestamp = datetime.now().strftime('%H:%M:%S')
    app._translate_count += 1
    app._total_prompt_tokens += pt
    app._total_completion_tokens += ct
    # No fabricated Japanese text, and no call into the legacy translation executor.
    app._browser.publish(msg_id, '', text, 'final')
    app._transcript.write_translation(msg_id, text)
    if app._overlay:
        app._overlay.add_message(msg_id, timestamp, '', 'ja', 0.0)
        app._overlay.update_translation(msg_id, text, ms)
        app._overlay.update_stats(app._asr_count, app._translate_count, app._total_prompt_tokens, app._total_completion_tokens, 0.0)
    if app._subwin and app._subwin.isVisible():
        app._subwin.update_text('', {'zh':text, 'zh-TW':text})
    log.info('Realtime1 direct translation (%.1fms, %.2fs audio)', ms, len(audio)/16000)
