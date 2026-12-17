"""Single active capture source. Source changes run on the capture thread."""
import logging
import threading
import queue
from browser_audio import BrowserAudioCapture

log = logging.getLogger('LiveTranslate')

class SwitchableAudio:
    def __init__(self, desktop_class, browser_mode, device=None, sample_rate=16000, chunk_duration=.032):
        self.desktop_class = desktop_class
        self.kw = dict(device=device, sample_rate=sample_rate, chunk_duration=chunk_duration)
        self.browser = BrowserAudioCapture(**self.kw)
        self.mode = bool(browser_mode)
        self.desktop = None
        self.mic = None
        self.lock = threading.RLock()
        self.running = False
        self.pending = None
        self.error = ''
        self._device_name = device

    def _new_desktop(self):
        self.desktop = self.desktop_class(**self.kw)
        self.desktop.set_mic_device(self.mic)
        return self.desktop

    def _active(self):
        return self.browser if self.mode else self.desktop

    def start(self):
        with self.lock:
            if self.running: return
            cap = self.browser if self.mode else self._new_desktop()
            cap.start()
            self.running = True

    def stop(self):
        with self.lock:
            self.running = False
            self.pending = None
            cap = self._active()
            if cap is not None: cap.stop()
            self.desktop = None

    def set_device(self, device):
        with self.lock:
            self._device_name = device
            self.kw['device'] = device
            if self.desktop is not None and not self.mode: self.desktop.set_device(device)

    def set_mic_device(self, device):
        with self.lock:
            self.mic = device
            if self.desktop is not None and not self.mode: self.desktop.set_mic_device(device)

    def get_audio(self, timeout=1.0):
        with self.lock:
            cap = self._active() if self.running else None
        return cap.get_audio(timeout=timeout) if cap is not None else None

    def request(self, mode):
        with self.lock:
            self.error = ''
            if not self.running:
                self.mode = bool(mode)
                return
            self.pending = bool(mode) if bool(mode) != self.mode else None

    def wanted(self):
        with self.lock: return self.pending

    def switch(self, mode):
        with self.lock:
            if not self.running or self.pending != mode: return
            old_mode = self.mode
            old = self._active()
            try:
                old.stop()
                self.desktop = None
                target = self.browser if mode else self._new_desktop()
                target.start()
                self.mode = mode
                log.info('Audio source switched: %s', 'Browser tab' if mode else 'WASAPI')
            except Exception as exc:
                self.error = f'Switch failed: {exc}'
                log.exception('Audio source switch failed')
                try:
                    target = self.browser if mode else self.desktop
                    if target is not None: target.stop()
                except Exception: pass
                self.desktop = None
                try:
                    (self.browser if old_mode else self._new_desktop()).start()
                except Exception:
                    self.running = False
                    log.exception('Audio source rollback failed')
            finally:
                self.pending = None

    def snapshot(self):
        # No token, device name, or transcript in status.
        with self.lock:
            return dict(mode='browser' if self.mode else 'wasapi', running=self.running,
                        pending=self.pending is not None, error=self.error)


def apply_pending_source(app):
    """Drain queued ASR at a barrier; discard unfinished VAD, retain completed translations."""
    audio = app._audio
    wanted = audio.wanted()
    if wanted is None: return
    done = threading.Event()
    try: app._asr_queue.put(('audio_switch_barrier', done), timeout=.1)
    except queue.Full: return
    # No new audio is read during the barrier. Never hold VAD lock while waiting.
    while app._running and not done.wait(.1):
        pass
    if not app._running: return
    with app._vad_lock:
        app._vad._reset()
        app._interim_active = False
        app._interim_pending = ''
        app._last_interim_samples = 0
        app._last_interim_check_time = 0.0
        app._interim_committed_tail = ''
    audio.switch(wanted)
