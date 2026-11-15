"""In-memory ring buffer of application log records (for the Settings → System log viewer). Records carry class names/job names only."""
import collections
import logging
import threading

_buf = collections.deque(maxlen=500)
_lock = threading.Lock()


class RingHandler(logging.Handler):
    def emit(self, record):
        try:
            with _lock:
                _buf.append({"ts": record.created, "level": record.levelname, "logger": record.name, "msg": record.getMessage()[:300]})
        except Exception:
            pass


def install():
    lg = logging.getLogger("katix")
    if not any(isinstance(h, RingHandler) for h in lg.handlers):
        lg.addHandler(RingHandler())
    lg.setLevel(logging.INFO)
    return lg


def tail(n=200):
    with _lock:
        return list(_buf)[-n:]
