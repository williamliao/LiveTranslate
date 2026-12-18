# LiveTranslate V1.7.4 latency telemetry
"""Optional loopback-only subtitle broadcast; no audio or model access."""
import asyncio
import hmac
import json
import logging
import threading
import time
from collections import OrderedDict

log = logging.getLogger('LiveTranslate')

class BrowserSubtitle:
    def __init__(self, config):
        self.config = config or {}
        self.enabled = bool(self.config.get('enabled', False))
        self.loop = None
        self.thread = None
        self.clients = set()
        self.rows = OrderedDict()
        self.server = None
        self.stopping = threading.Event()

    def start(self):
        if not self.enabled or (self.thread and self.thread.is_alive()):
            return
        token = self.config.get('token', '')
        origin = self.config.get('origin', '')
        if not isinstance(token, str) or len(token) < 32 or not isinstance(origin, str) or not origin.startswith('chrome-extension://'):
            log.warning('Browser subtitles disabled: configure token and extension origin')
            return
        self.stopping.clear()
        self.thread = threading.Thread(target=self._run, daemon=True, name='browser-subtitle')
        self.thread.start()

    def _run(self):
        try:
            asyncio.run(self._serve())
        except Exception as exc:
            log.warning('Browser subtitle server unavailable: %s', type(exc).__name__)
        finally:
            self.loop = None

    async def _serve(self):
        from websockets.asyncio.server import serve
        self.loop = asyncio.get_running_loop()
        self.rows.clear()
        async with serve(self._handler, '127.0.0.1', int(self.config.get('port', 8766)), origins=[self.config['origin']], max_size=4096, max_queue=4, compression=None, open_timeout=3, close_timeout=1) as server:
            self.server = server
            log.info('Browser subtitle server ready on loopback')
            while not self.stopping.is_set():
                await asyncio.sleep(.1)
        self.server = None
        self.clients.clear()

    async def _handler(self, ws):
        if len(self.clients) >= 8:
            await ws.close(1013); return
        try:
            raw = await asyncio.wait_for(ws.recv(), 3)
            data = json.loads(raw)
            token = data.get('token', '') if isinstance(data, dict) else ''
            if not isinstance(token, str) or not hmac.compare_digest(token.encode(), self.config['token'].encode()):
                await ws.close(1008); return
            self.clients.add(ws)
            await ws.wait_closed()
        except Exception:
            await ws.close(1008)
        finally:
            self.clients.discard(ws)

    def publish(self, segment_id, source, translation='', state='source'):
        loop = self.loop
        if not loop or self.stopping.is_set(): return
        try:
            loop.call_soon_threadsafe(self._publish, int(segment_id), str(source or '')[:8192], str(translation or '')[:8192], state)
        except RuntimeError:
            pass

    def _publish(self, sid, source, translation, state, capture_session=None):  # V1.8.5 reliability
        from websockets.asyncio.server import broadcast
        revision = self.rows.get(sid, 0) + 1
        self.rows[sid] = revision
        while len(self.rows) > 128: self.rows.popitem(last=False)
        broadcast(self.clients, json.dumps(dict(type='subtitle', segment_id=sid, revision=revision, source=source, translation=translation, state=state, published_ms=time.time_ns() // 1_000_000, capture_session=capture_session), ensure_ascii=False))

    def stop(self):
        self.stopping.set()
        if self.thread: self.thread.join(timeout=3)
