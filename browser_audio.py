# LiveTranslate V1.8.0 Realtime1 direct mode
# LiveTranslate V1.7.4 latency telemetry
# LiveTranslate V1.7.3 dynamic glossary
"""Optional tab audio input, using the existing authenticated loopback server."""
import asyncio
import hmac
import json
import logging
import queue
import threading
import numpy as np
from browser_subtitle import BrowserSubtitle
from glossary_router import channel_key

log = logging.getLogger('LiveTranslate')

class BrowserAudioCapture:
    def __init__(self, device=None, sample_rate=16000, chunk_duration=.032):
        if sample_rate != 16000:
            raise ValueError('Browser audio requires 16000 Hz')
        self.samples = int(sample_rate * chunk_duration)
        if not 1 <= self.samples <= 16000:
            raise ValueError('Invalid audio chunk duration')
        self._device_name = '__browser__'
        self._queue = queue.Queue(maxsize=max(2, int(.5 / chunk_duration)))
        self._lock = threading.Lock()
        self._running = False
        self._pending = bytearray()
        self.owner = None
        self.profile_revision = 0
        self.profile_ack = -1
        self.profile_channel = ''
        self.capture_session = None  # V1.8.5 reliability
        self.epoch = 0
        self.frames = 0
        self.rms = 0.0

    def set_device(self, device):
        pass  # desktop selection is ignored in explicit browser mode

    def set_mic_device(self, device):
        pass

    def start(self):
        with self._lock:
            self._clear()
            self._running = True
        log.info('Browser audio mode: waiting for selected tab')

    def stop(self):
        with self._lock:
            self._running = False
            self.epoch += 1
            self.capture_session = None
            self.profile_ack = -1
            self._clear()

    def _clear(self):
        self._pending.clear()
        while True:
            try: self._queue.get_nowait()
            except queue.Empty: break

    def get_audio(self, timeout=1.0):
        try: return self._queue.get(timeout=timeout), None
        except queue.Empty: return None

    def profile_session(self):
        with self._lock:
            if not self._running or self.owner is None or self.capture_session is None:
                return None
            return self.profile_revision, self.profile_channel

    def ack_profile(self, revision):
        with self._lock:
            if self._running and self.owner is not None and revision == self.profile_revision:
                self.profile_ack = revision

    def snapshot(self):
        with self._lock:
            return {"frames": self.frames, "rms": self.rms, "connected": self.owner is not None}

    def feed(self, data, epoch=None):
        with self._lock:
            if not self._running or (epoch is not None and epoch != self.epoch): return False
            self._pending.extend(data)
            size = self.samples * 2
            while len(self._pending) >= size:
                raw = bytes(self._pending[:size]); del self._pending[:size]
                chunk = np.frombuffer(raw, dtype='<i2').astype(np.float32) / 32768.0
                try: self._queue.put_nowait(chunk)
                except queue.Full:
                    self._clear()
                    return False
            self.frames += 1
            values = np.frombuffer(data, dtype="<i2").astype(np.float32) / 32768.0
            self.rms = float(np.sqrt(np.mean(values ** 2)))
            return True

class BrowserAudioSubtitle(BrowserSubtitle):
    def __init__(self, config, capture, source=None):
        super().__init__(config)
        self.capture = capture
        self.source = source
        self.glossary_router = None
        self.latency = None

    async def _handler(self, ws):
        if ws.request.path != '/audio':
            return await self._subtitle_handler(ws)
        cap = self.capture
        try:
            raw = await asyncio.wait_for(ws.recv(), 3)
            data = json.loads(raw)
            token = data.get('token', '') if isinstance(data, dict) else ''
            if not isinstance(token, str) or not hmac.compare_digest(token.encode(), self.config['token'].encode()):
                await ws.close(1008, 'Invalid token'); return
            if cap is None or not cap._running:
                await ws.close(1008, 'Browser audio mode not enabled'); return
            if cap.owner is not None:
                await ws.close(1008, 'Another tab is capturing'); return
            with cap._lock:
                cap.owner = ws
                import uuid
                session_id = uuid.uuid4().hex
                cap.capture_session = session_id
                cap.profile_revision += 1
                profile_revision = cap.profile_revision
                cap.profile_channel = channel_key(data.get('channel'))
                epoch = cap.epoch
                cap.frames = 0
                cap.rms = 0.0
            if self.glossary_router is not None:
                # Wait for capture-thread barrier before allowing new PCM.
                deadline = asyncio.get_running_loop().time() + 3.5
                while True:
                    with cap._lock:
                        valid = cap._running and cap.epoch == epoch and cap.owner is ws
                        acknowledged = cap.profile_ack == profile_revision
                    if not valid:
                        await ws.close(1000, 'Audio source changed'); return
                    if acknowledged: break
                    if asyncio.get_running_loop().time() >= deadline:
                        await ws.close(1013, 'Glossary boundary busy; start again'); return
                    await asyncio.sleep(.025)
            await ws.send(json.dumps({'type':'audio_ready','capture_session':session_id}))
            log.info('Browser audio client authenticated')
            while True:
                if not cap._running or cap.epoch != epoch:
                    await ws.close(1000, 'Audio source changed'); break
                try:
                    packet = await asyncio.wait_for(ws.recv(), 5)
                except asyncio.TimeoutError:
                    await ws.close(1013, 'Audio frames stalled'); break
                if not isinstance(packet, bytes) or len(packet) != 1024:
                    await ws.close(1008, 'Expected 512 PCM16 samples'); break
                if not cap.feed(packet, epoch):
                    if not cap._running or cap.epoch != epoch:
                        await ws.close(1000, 'Audio source changed')
                    else:
                        await ws.close(1013, 'Audio queue full')
                    break
                snap = cap.snapshot()
                if snap['frames'] == 1 or snap['frames'] % 16 == 0:
                    await ws.send(json.dumps({'type': 'audio_stats', **snap}))
        except Exception as exc:
            log.debug('Browser audio ended: %s', type(exc).__name__)
        finally:
            if cap is not None and cap.owner is ws:
                with cap._lock:
                    cap.owner = None
                    cap.profile_channel = ''
                    cap.capture_session = None
                    cap._clear()
                log.info('Browser audio client disconnected')

    def publish_rt1(self, key, segment_id, source, translation='', state='source'):
        loop = self.loop
        if not loop or self.stopping.is_set(): return
        try:
            loop.call_soon_threadsafe(self._publish_rt1, key, int(segment_id), str(source or '')[:8192], str(translation or '')[:8192], state)
        except RuntimeError:
            pass

    def _publish_rt1(self, key, sid, source, translation, state):
        valid = getattr(self, 'rt1_valid', None)
        if not valid or not valid(key) or self.stopping.is_set(): return
        if key[0] == 'browser':
            cap = self.capture
            with cap._lock:
                if not cap._running or cap.owner is None or (cap.profile_revision, cap.profile_channel) != key[1]: return
                session = cap.capture_session
            if not session: return
        else:
            session = 'wasapi'
        if valid(key):
            self._publish(sid, source, translation, state, session)

    async def _subtitle_handler(self, ws):
        if len(self.clients) >= 8:
            await ws.close(1013); return
        try:
            data = json.loads(await asyncio.wait_for(ws.recv(), 3))
            token = data.get('token', '') if isinstance(data, dict) else ''
            if not isinstance(token, str) or not hmac.compare_digest(token.encode(), self.config['token'].encode()):
                await ws.close(1008); return
            self.clients.add(ws)
            await ws.send(json.dumps({'type':'auth_ok'}))
            while True:
                if self.source is not None:
                    # Avoid blocking the event loop on a WASAPI switch.
                    snap = await asyncio.to_thread(self.source.snapshot)
                    if self.glossary_router is not None:
                        snap.update(self.glossary_router.status())
                    if self.latency is not None:
                        snap["latency"] = self.latency.snapshot()
                    snap["pipeline_mode"] = getattr(self, "pipeline_mode", "cascade")
                    hints = getattr(self, "rt1_glossary_hints", None)  # V1.8.3 Realtime1 glossary
                    if hints is not None and self.glossary_router is not None:
                        snap["rt1_glossary_hints"] = hints.status(self.glossary_router.snapshot().revision)
                    await ws.send(json.dumps({'type':'source_status', **snap}))
                try: await asyncio.wait_for(ws.wait_closed(), 1)
                except asyncio.TimeoutError: continue
                break
        except Exception:
            await ws.close(1008)
        finally:
            self.clients.discard(ws)
