"""Ephemeral ASR preview, separate from final segment IDs and transcripts."""
import threading


class ASRPreview:
    def __init__(self, publish):
        self._publish = publish
        self._lock = threading.RLock()
        self._epoch = 0
        self._active = False

    def ticket(self):
        with self._lock:
            return self._epoch

    def show(self, ticket, text, publisher=None):  # V1.8.5 reliability
        text = text.strip()
        if not text or not any(c.isalnum() for c in text):
            return False
        with self._lock:
            if ticket != self._epoch:
                return False
            (publisher or self._publish)(0, text, '', 'asr_partial')
            self._active = True
            return True

    def clear(self):
        with self._lock:
            self._epoch += 1
            if self._active:
                self._publish(0, '', '', 'asr_clear')
                self._active = False
