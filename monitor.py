"""Error reports and build heartbeats for the operator. Everything here is OFF unless its setting is set, and nothing
here may ever break the app: every call swallows its own errors.

Settings (environment variables, Railway > Variables)
  SENTRY_DSN             turn on Sentry error reports (server crashes, failed builds, and the app's own script
                         errors sent from phones through POST /api/client-error). Errors only: no performance tracing,
                         no request bodies, no cookies, no names.
  SENTRY_ENV             label shown in Sentry (default "production")
  BUILD_HEARTBEAT_URL    a heartbeat address (Better Stack "Heartbeat" monitor). The server calls it after every good
                         build, so a monitor can tell you when builds STOP going through even though the site is up.

Railway cost: the Sentry library sends only when something breaks, and repeats of the same error are dropped here for
an hour, so a loop that keeps failing sends one report an hour, not thousands (the free plan allows 5,000 a month).
"""
import os
import threading
import time

DSN = (os.environ.get("SENTRY_DSN") or "").strip()
HEARTBEAT = (os.environ.get("BUILD_HEARTBEAT_URL") or "").strip()
REPEAT_S = 3600                    # the same error is reported at most once an hour
CLIENT_MAX_HOUR = 30               # phones' script errors: at most this many reports an hour in all
_ON = {"sentry": False}
_SEEN = {}
_CLIENT = {"hour": 0, "n": 0}
_LOCK = threading.Lock()


def init():
    """Start Sentry when SENTRY_DSN is set and the library is installed. Returns True when reports will be sent."""
    if not DSN:
        return False
    try:
        import sentry_sdk
        sentry_sdk.init(dsn=DSN, environment=os.environ.get("SENTRY_ENV") or "production",
                        release=(os.environ.get("RAILWAY_GIT_COMMIT_SHA") or "")[:12] or None,
                        traces_sample_rate=0.0, max_breadcrumbs=20)      # no tracing; names/cookies off by default
        _ON["sentry"] = True
    except Exception:
        _ON["sentry"] = False
    return _ON["sentry"]


def on():
    return _ON["sentry"]


def _fresh(key, now=None):
    """True the first time a key is seen in REPEAT_S (and remembers it)."""
    now = time.time() if now is None else now
    with _LOCK:
        last = _SEEN.get(key)
        if last is not None and now - last < REPEAT_S:
            return False
        _SEEN[key] = now
        if len(_SEEN) > 500:
            for k, _ in sorted(_SEEN.items(), key=lambda kv: kv[1])[:250]:
                _SEEN.pop(k, None)
        return True


def message(text, level="error", key=None, **extra):
    """Report one problem (a failed build, a held-back update). Repeats within an hour are dropped."""
    if not _ON["sentry"] or not _fresh(key or text):
        return False
    try:
        import sentry_sdk
        with sentry_sdk.new_scope() as scope:
            if extra:
                scope.set_context("details", {k: str(v) for k, v in extra.items()})
            sentry_sdk.capture_message(text, level=level)
        return True
    except Exception:
        return False


def exception(err, where=""):
    """Report an exception the server caught (a request that crashed). Repeats within an hour are dropped."""
    if not _ON["sentry"] or not _fresh(f"{where}:{type(err).__name__}:{err}"):
        return False
    try:
        import sentry_sdk
        with sentry_sdk.new_scope() as scope:
            if where:
                scope.set_tag("where", where)
            sentry_sdk.capture_exception(err)
        return True
    except Exception:
        return False


def client_error(body, now=None):
    """A script error from the app on a phone (web/app.js sends message, source, line and stack, nothing personal)."""
    if not _ON["sentry"] or not isinstance(body, dict):
        return False
    now = time.time() if now is None else now
    hour = int(now // 3600)
    with _LOCK:
        if _CLIENT["hour"] != hour:
            _CLIENT.update(hour=hour, n=0)
        if _CLIENT["n"] >= CLIENT_MAX_HOUR:
            return False
        _CLIENT["n"] += 1
    msg = str(body.get("msg") or "script error")[:300]
    src = str(body.get("src") or "")[:200]
    line = str(body.get("line") or "")[:12]
    return message(f"App: {msg}", key=f"client:{msg}:{src}:{line}", source=src, line=line,
                   stack=str(body.get("stack") or "")[:2000], page=str(body.get("page") or "")[:100],
                   app=str(body.get("v") or "")[:40])


def heartbeat():
    """Tell the heartbeat monitor a build went through. In the background; never waits, never fails."""
    if not HEARTBEAT:
        return False

    def go():
        try:
            import requests
            requests.get(HEARTBEAT, timeout=10)
        except Exception:
            pass
    threading.Thread(target=go, daemon=True).start()
    return True
