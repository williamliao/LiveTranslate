"""Rolling client-observed ASR metrics; no transcript content stored."""
import logging
import math
from collections import deque
from threading import Lock

log = logging.getLogger("LiveTranslate.ASR.Metrics")

class ASRMetrics:
    def __init__(self, window=100, report_every=20):
        self.window = window
        self.report_every = report_every
        self._lock = Lock()
        self._samples = {}
        self._counts = {}
        self._errors = {}

    def error(self, backend):
        with self._lock:
            self._errors[backend] = self._errors.get(backend, 0) + 1

    def record(self, backend, audio_seconds, ms, has_result):
        with self._lock:
            samples = self._samples.setdefault(backend, deque(maxlen=self.window))
            samples.append((float(audio_seconds), float(ms), bool(has_result)))
            count = self._counts[backend] = self._counts.get(backend, 0) + 1
            if count % self.report_every == 0:
                data = self._snapshot(backend)
                log.info("ASR stats [%s] calls=%d window=%d mean=%.0fms p95=%.0fms RTF=%.3f no_result=%d errors_total=%d",
                         backend, count, data['n'], data['mean_ms'], data['p95_ms'], data['rtf'], data['no_result'], data['errors_total'])

    def _snapshot(self, backend):
        samples = list(self._samples.get(backend, ()))
        n = len(samples)
        lat = sorted(x[1] for x in samples)
        audio = sum(x[0] for x in samples)
        return dict(n=n, mean_ms=sum(lat)/n if n else 0,
                    p95_ms=lat[math.ceil(.95*n)-1] if n else 0,
                    rtf=sum(lat)/1000/audio if audio else 0,
                    no_result=sum(not x[2] for x in samples),
                    errors_total=self._errors.get(backend, 0))

    def snapshot(self, backend):
        with self._lock:
            return self._snapshot(backend)
