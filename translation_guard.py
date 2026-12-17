# LiveTranslate V1.7.4 latency telemetry
# LiveTranslate V1.7.3 dynamic glossary
"""Bounded, demand-driven circuit breaker for live translation."""
import logging
import threading
import time

log = logging.getLogger('LiveTranslate.TranslationGuard')


def unavailable(exc):
    return getattr(exc, 'status_code', None) == 503


class TranslationGuard:
    def __init__(self, clock=time.monotonic, cooldown=10, max_age=15, max_pending=4):
        self.clock = clock
        self.cooldown = cooldown
        self.max_age = max_age
        self.max_pending = max_pending
        self.lock = threading.RLock()
        self.epoch = 0
        self.until = 0
        self.pending = 0
        self.probe = False
        self.failures = 0

    def reset(self):
        with self.lock:
            self.epoch += 1
            self.until = 0
            self.probe = False
            self.failures = 0
            # Outstanding tickets still count until their callbacks finish.

    def reserve(self):
        with self.lock:
            now = self.clock()
            if now < self.until or self.probe or self.pending >= self.max_pending:
                return None
            probe = bool(self.failures)
            if probe:
                self.probe = True
            self.pending += 1
            return (self.epoch, now, probe)

    def valid(self, ticket):
        with self.lock:
            epoch, queued, probe = ticket
            now = self.clock()
            return (epoch == self.epoch and now - queued <= self.max_age
                    and now >= self.until and (not self.failures or probe))

    def release(self, ticket):
        with self.lock:
            self.pending -= 1
            if ticket[0] == self.epoch and ticket[2]:
                self.probe = False

    def blocked(self):
        with self.lock:
            return bool(self.failures)

    def fail(self, ticket):
        with self.lock:
            if ticket[0] != self.epoch:
                return
            self.epoch += 1  # invalidate all queued work from before the outage
            self.failures += 1
            self.probe = False
            delay = min(60, self.cooldown * 2 ** min(6, self.failures - 1))
            self.until = self.clock() + delay
            log.warning('Translation unavailable (HTTP 503); source-only for %ss', delay)

    def success(self, ticket):
        with self.lock:
            if ticket[0] == self.epoch and ticket[2] and self.failures:
                self.failures = 0
                self.until = 0
                self.probe = False
                log.info('Translation service recovered')


def submit_live(app, fn, *args):
    """All primary jobs go through one bounded admission gate."""
    guard = app._translation_guard
    primary = getattr(fn, '__name__', '') == '_translate_async'
    def skip():
        if primary:
            app._latency.skip()
            msg_id, text = args[:2]
            app._finish_source_only(msg_id, text, guard.blocked())
    route = app._glossary.snapshot()
    ticket = guard.reserve()
    if ticket is None:
        skip()
        return None
    def run():
        try:
            if not guard.valid(ticket):
                skip()
                return
            # The primary method handles UI and errors; its return signals 503.
            app._translation_ticket = ticket
            with app._glossary.pin(route):
                # Primary executor serializes histories; clear on session change.
                if getattr(app, '_last_translation_profile', None) != route.revision:
                    if app._translator is not None:
                        app._translator.clear_history()
                    app._last_translation_profile = route.revision
                if primary:
                    app._latency.record("tl_queue", (time.monotonic() - ticket[1]) * 1000)
                fn(*args)
        finally:
            app._translation_ticket = None
            guard.release(ticket)
    try:
        return app._primary_tl_executor.submit(run)
    except RuntimeError:
        guard.release(ticket)
        skip()
        return None
