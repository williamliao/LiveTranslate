# V1.8.5 reliability
# V1.8.2 Realtime1 preview
# LiveTranslate V1.8.0 Realtime1 direct mode
"""Bounded local latency statistics. All durations are milliseconds."""
from collections import deque
import math
import threading

KEYS = ('asr_final_queue','asr_interim_queue','asr_final','asr_interim',
        'tl_queue','tl_first_text','tl_total','tl_queue_to_final','rt1_queue','rt1_call','rt1_preview_queue','rt1_preview_call')

class LatencyTelemetry:
    def __init__(self, capacity=200):
        self.lock = threading.Lock()
        self.rows = {k: deque(maxlen=capacity) for k in KEYS}
        self.skipped = 0
        self.skip_reasons = {}
        self.preview_reasons = {}

    def clear(self):
        with self.lock:
            for row in self.rows.values(): row.clear()
            self.skipped = 0
            self.skip_reasons.clear()
            self.preview_reasons.clear()

    def record(self, key, value):
        if key not in self.rows or not math.isfinite(value) or value < 0: return
        with self.lock: self.rows[key].append(value)

    def skip(self, reason='unspecified'):
        with self.lock:
            self.skipped += 1
            if len(self.skip_reasons)>=32 and reason not in self.skip_reasons: reason='other'
            self.skip_reasons[reason]=self.skip_reasons.get(reason,0)+1

    def preview_skip(self, reason):
        with self.lock:
            if len(self.preview_reasons)>=32 and reason not in self.preview_reasons: reason='other'
            self.preview_reasons[reason]=self.preview_reasons.get(reason,0)+1

    def snapshot(self):
        with self.lock:
            rows = {k: tuple(v) for k,v in self.rows.items()}
            skipped = self.skipped
            reasons = dict(self.skip_reasons)
            preview = dict(self.preview_reasons)
        out = {}
        for k, values in rows.items():
            if not values: continue
            ordered = sorted(values); n = len(values)
            out[k] = dict(n=n, latest=round(values[-1],1), mean=round(sum(values)/n,1),
                          p50=round(ordered[math.ceil(n*.50)-1],1),
                          p95=round(ordered[math.ceil(n*.95)-1],1), max=round(ordered[-1],1))
        return dict(metrics=out, skipped=skipped, skip_reasons=reasons, preview_skip_reasons=preview)
