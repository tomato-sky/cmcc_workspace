import threading
import time

try:
    from curl_cffi import requests as creq
except ImportError:
    creq = None

IMPERSONATE = "chrome120"
IMPERSONATE_SMS = "chrome124"

IDLE_TIMEOUT = 120
MAX_IDLE = 8
MAX_ACTIVE = 12

_lock = threading.Condition()
_idle = []
_active = 0


def available() -> bool:
    return creq is not None


def _new_session(impersonate: str):
    s = creq.Session(impersonate=impersonate, trust_env=False)
    try:
        s._cmcc_imp = impersonate
    except Exception:
        pass
    return s


def _close_quiet(sess):
    try:
        if sess is not None:
            sess.close()
    except Exception:
        pass


def acquire(impersonate: str = IMPERSONATE):
    global _active
    if creq is None:
        return None
    with _lock:
        for i, (sess, imp, ts) in enumerate(_idle):
            if imp == impersonate:
                _idle.pop(i)
                _active += 1
                return sess
        if _active < MAX_ACTIVE:
            _active += 1
            new_s = _new_session(impersonate)
            return new_s
        deadline = time.time() + 60
        while _active >= MAX_ACTIVE:
            if time.time() >= deadline:
                raise TimeoutError('连接池繁忙，请稍后重试。')
            _lock.wait(timeout=5)
            for i, (sess, imp, ts) in enumerate(_idle):
                if imp == impersonate:
                    _idle.pop(i)
                    _active += 1
                    return sess
            if _active < MAX_ACTIVE:
                _active += 1
                return _new_session(impersonate)
        _active += 1
        return _new_session(impersonate)


def release(sess):
    global _active
    if sess is None:
        return
    # 跨账号串扰防护：归还前清 cookie jar，下一账号不得带上上一会话票据。
    try:
        sess.cookies.clear()
    except Exception:
        pass
    with _lock:
        _active = max(0, _active - 1)
        imp = getattr(sess, "_cmcc_imp", IMPERSONATE)
        if len(_idle) < MAX_IDLE:
            _idle.append((sess, imp, time.time()))
        else:
            _close_quiet(sess)
        _lock.notify()


def discard(sess):
    global _active
    if sess is None:
        return
    with _lock:
        _active = max(0, _active - 1)
        _lock.notify()
    _close_quiet(sess)


def get_session(impersonate: str = IMPERSONATE):
    if creq is None:
        return None
    return acquire(impersonate)


def put_session(sess):
    release(sess)


def close_all():
    global _active
    with _lock:
        items = list(_idle)
        _idle.clear()
        _active = 0
        _lock.notify_all()
    for sess, _imp, _ts in items:
        _close_quiet(sess)


def reap_idle():
    now = time.time()
    dead = []
    with _lock:
        for i, (sess, imp, ts) in enumerate(_idle):
            if now - ts >= IDLE_TIMEOUT:
                dead.append(_idle.pop(i))
        _lock.notify_all()
    for sess, _imp, _ts in dead:
        _close_quiet(sess)
    return len(dead)


def stats() -> dict:
    with _lock:
        return {"idle": len(_idle), "active": _active,
                "impl": "curl_cffi" if creq else "urllib"}

