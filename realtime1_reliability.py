"""Bounded loopback HTTP exchange; no retries, model management or remote URLs."""
import http.client
import json
import socket
import threading
import time

class RequestFailure(Exception):
    pass

class FormatFailure(Exception):
    pass

def exchange(port, method, path, headers, body, deadline):
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        raise RequestFailure('timeout')
    conn = http.client.HTTPConnection('127.0.0.1', port, timeout=remaining)
    timer = None
    expired = threading.Event()
    try:
        conn.connect()
        sock = conn.sock
        def abort():
            expired.set()
            try: sock.shutdown(socket.SHUT_RDWR)
            except OSError: pass
        remaining = deadline - time.monotonic()
        if remaining <= 0: raise RequestFailure('timeout')
        timer = threading.Timer(remaining, abort)
        timer.daemon = True
        timer.start()
        conn.request(method, path, body=body, headers=headers)
        with conn.getresponse() as response:
            if response.status != 200:
                raise RequestFailure('http_' + str(response.status))
            raw = response.read(1024*1024+1)
        if expired.is_set() or time.monotonic() >= deadline:
            raise RequestFailure('timeout')
        if len(raw) > 1024*1024: raise FormatFailure('response_too_large')
        try: return json.loads(raw)
        except (ValueError, UnicodeError): raise FormatFailure('invalid_json') from None
    except (OSError, http.client.HTTPException) as exc:
        raise RequestFailure('timeout' if expired.is_set() or isinstance(exc, TimeoutError) else 'connection') from None
    finally:
        if timer: timer.cancel()
        conn.close()

def verify_model(port, headers, model, deadline):
    try:
        obj = exchange(port, 'GET', '/v1/models', headers, None, deadline)
        ids = [x['id'] for x in obj['data'] if isinstance(x, dict) and isinstance(x.get('id'), str)]
    except (FormatFailure, KeyError, TypeError):
        raise RequestFailure('model_unverified') from None
    if set(ids) != {model}:
        raise RequestFailure('wrong_model')
