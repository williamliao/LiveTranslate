"""Local, allowlisted channel-to-translation-glossary routing."""
import contextvars
from contextlib import contextmanager
from dataclasses import dataclass
import json
import logging
from pathlib import Path
import re
import threading
from copy import deepcopy
from glossary import Glossary

log = logging.getLogger('LiveTranslate.GlossaryRouter')


def channel_key(value):
    if not isinstance(value, str) or len(value) > 100:
        return ''
    if re.fullmatch(r'youtube:UC[A-Za-z0-9_-]{22}', value):
        return value
    if re.fullmatch(r'youtube:@[\w.-]{3,30}', value):
        return 'youtube:' + value[8:].casefold()
    return ''


@dataclass(frozen=True)
class Route:
    channel: str
    names: tuple
    glossary: object
    mode: str
    revision: int


class GlossaryRouter:
    def __init__(self, config, base_dir):
        self.config = deepcopy(config or {})
        self.base = Path(base_dir)
        self.rules = self.base / 'glossary_profiles.local.json'
        self.default = Glossary(self.config, self.base)
        names = self.config.get('active', [])
        self.default_names = (names,) if isinstance(names, str) else tuple(names)
        self._lock = threading.RLock()
        self._revision = 0
        self._route = Route('', self.default_names, self.default, 'default', 0)
        self._pinned = contextvars.ContextVar('lt_glossary_route', default=None)

    def hotwords(self, language='auto'):
        # ASR worker settings stay unchanged; dynamic profiles are TL-only.
        return self.default.hotwords(language)

    def snapshot(self):
        with self._lock:
            return self._route

    def status(self):
        r = self.snapshot()
        return {'glossary_channel': r.channel, 'glossary_files': list(r.names),
                'glossary_mode': r.mode}

    @contextmanager
    def pin(self, route):
        token = self._pinned.set(route)
        try:
            yield
        finally:
            self._pinned.reset(token)

    def prompt(self, text, source_language, target_language):
        r = self._pinned.get() or self.snapshot()
        return r.glossary.prompt(text, source_language, target_language)

    def select(self, channel):
        key = channel_key(channel)
        selected, names, mode = self.default, self.default_names, 'default'
        if key and self.config.get('enabled', False):
            try:
                with self.rules.open('rb') as f:
                    raw = f.read(65537)
                if len(raw) > 65536:
                    raise ValueError('profile file too large')
                rules = json.loads(raw.decode('utf-8-sig'))
                channels = rules['channels']
                if not isinstance(channels, dict) or len(channels) > 512:
                    raise ValueError('channels must be an object with at most 512 entries')
                matches = [v for k, v in channels.items() if channel_key(k) == key]
                if len(matches) > 1:
                    raise ValueError('duplicate normalized channel key')
                if matches:
                    files = matches[0]
                    if not isinstance(files, list) or len(files) > 16:
                        raise ValueError('profile must be a list of at most 16 filenames')
                    if not all(isinstance(n, str) and re.fullmatch(r'[A-Za-z0-9_-]+\.json', n) for n in files):
                        raise ValueError('profile accepts JSON basenames only')
                    names = tuple(dict.fromkeys(files))
                    cfg = deepcopy(self.config)
                    cfg['active'] = list(names)
                    selected = Glossary(cfg, self.base)
                    if selected._last_error is not None:
                        raise ValueError('profile glossary could not be loaded')
                    mode = 'matched'
            except FileNotFoundError:
                pass
            except (OSError, ValueError, TypeError, KeyError) as e:
                log.warning('Glossary profile invalid; using default (%s)', type(e).__name__)
                selected, names, mode = self.default, self.default_names, 'fallback'
        with self._lock:
            self._revision += 1
            self._route = Route(key, names, selected, mode, self._revision)
        log.info('Glossary profile: %s | %s | %s', key or 'no channel', mode, ', '.join(names) or '(none)')


def synchronize_profile(app, previous):
    """Capture-thread boundary: finish queued ASR before changing profile.

    Audio handshake waits for acknowledgement, so new PCM cannot reach old VAD.
    """
    cap = app._audio.browser
    current = cap.profile_session() if app._audio.mode else None
    if current == previous:
        return previous
    import queue
    done = threading.Event()
    while app._running:
        try:
            app._asr_queue.put(('audio_switch_barrier', done), timeout=.1)
            break
        except queue.Full:
            continue
    while app._running and not done.wait(.1):
        pass
    if not app._running:
        return previous
    # A disconnect/reconnect during the barrier must not acknowledge stale metadata.
    current = cap.profile_session() if app._audio.mode else None
    with app._vad_lock:
        app._vad._reset()
        app._interim_active = False
        app._interim_pending = ''
        app._last_interim_samples = 0
        app._last_interim_check_time = 0.0
        app._interim_committed_tail = ''
    app._asr_preview.clear()
    app._glossary.select(current[1] if current else '')
    if current:
        cap.ack_profile(current[0])
    return current
