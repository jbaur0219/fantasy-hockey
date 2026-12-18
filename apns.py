#!/usr/bin/env python3
"""
APPLE PUSH for the iPhone app (native/). The web app's alerts go through Web Push (notify.py); the App Store app gets a
device token from Apple instead, and its alerts go straight to Apple's push service (APNs) from here.

Off until these Railway Variables are set (all from the Apple developer account, Certificates, Identifiers & Profiles
> Keys > a key with "Apple Push Notifications service" ticked):
  APNS_KEY        the .p8 file's text (the whole thing, BEGIN/END lines included; \\n for line breaks also works)
  APNS_KEY_ID     the key's 10-character id
  APNS_TEAM_ID    the developer account's 10-character Team ID
  APNS_TOPIC      the app's bundle id (default app.ryft.ios)

A phone row in subs.json for the app: {"endpoint": "apns:<token>", "apns": "<token>", "env": "production"|"sandbox",
"user": ...}. TestFlight and App Store builds use production; a build run from Xcode uses sandbox.

send() answers in notify.send's shape ([{endpoint, ok, code, detail, dead}]) so the server's alert log, "dead phone"
cleanup and test alert treat both kinds of phone the same way.
"""
import base64
import json
import os
import re
import threading
import time

HOSTS = {"production": "https://api.push.apple.com", "sandbox": "https://api.sandbox.push.apple.com"}
TOKEN_RE = re.compile(r"^[0-9a-fA-F]{64,200}$")
_JWT = {"tok": "", "at": 0.0}
_LOCK = threading.Lock()


def _env(k, default=""):
    return (os.environ.get(k) or default).strip()


def configured():
    return bool(_env("APNS_KEY") and _env("APNS_KEY_ID") and _env("APNS_TEAM_ID"))


def topic():
    return _env("APNS_TOPIC", "app.ryft.ios")


def valid_token(tok):
    return bool(TOKEN_RE.match(str(tok or "")))


def _b64u(b):
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode()


def make_jwt(key_pem, key_id, team_id, now=None):
    """Apple's provider token: an ES256-signed JWT (good for an hour; we make a new one every 50 minutes)."""
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature
    key = serialization.load_pem_private_key(key_pem.encode(), password=None)
    head = _b64u(json.dumps({"alg": "ES256", "kid": key_id}, separators=(",", ":")).encode())
    claims = _b64u(json.dumps({"iss": team_id, "iat": int(now or time.time())}, separators=(",", ":")).encode())
    r, s = decode_dss_signature(key.sign(f"{head}.{claims}".encode(), ec.ECDSA(hashes.SHA256())))
    return f"{head}.{claims}.{_b64u(r.to_bytes(32, 'big') + s.to_bytes(32, 'big'))}"


def _jwt():
    with _LOCK:
        if not _JWT["tok"] or time.time() - _JWT["at"] > 50 * 60:
            pem = _env("APNS_KEY").replace("\\n", "\n")
            _JWT["tok"], _JWT["at"] = make_jwt(pem, _env("APNS_KEY_ID"), _env("APNS_TEAM_ID")), time.time()
        return _JWT["tok"]


def body_for(payload):
    """The alert as Apple wants it. url/open ride along so a tap opens the right screen (the app reads them)."""
    aps = {"alert": {"title": str(payload.get("title") or "Ryft"), "body": str(payload.get("body") or "")},
           "sound": "default"}
    if isinstance(payload.get("badge"), int):
        aps["badge"] = max(0, payload["badge"])
    if payload.get("tag"):
        aps["thread-id"] = str(payload["tag"])[:64]
    return {"aps": aps, "url": str(payload.get("url") or "./")}


def send(subs, payload, client=None):
    """Push `payload` (title, body, url, tag, badge) to these app phones. Never raises for one bad phone."""
    out = []
    if not subs:
        return out
    if not configured():
        return [{"endpoint": s.get("endpoint"), "ok": False, "code": None,
                 "detail": "Apple push isn't set up on the server (APNS_KEY)"} for s in subs]
    try:
        import httpx
        own = client is None
        client = client or httpx.Client(http2=True, timeout=15)
    except Exception as e:                              # httpx[http2] missing: say so instead of crashing a build
        return [{"endpoint": s.get("endpoint"), "ok": False, "code": None, "detail": f"{type(e).__name__}: {e}"[:160]}
                for s in subs]
    try:
        data = json.dumps(body_for(payload)).encode()
        for s in subs:
            ep, tok = s.get("endpoint"), str(s.get("apns") or "")
            hdr = {"authorization": f"bearer {_jwt()}", "apns-topic": topic(), "apns-push-type": "alert",
                   "apns-priority": "10", "apns-expiration": str(int(time.time()) + 6 * 3600)}
            if payload.get("tag"):
                hdr["apns-collapse-id"] = str(payload["tag"])[:64]
            try:
                r = client.post(f"{HOSTS.get(s.get('env'), HOSTS['production'])}/3/device/{tok}", content=data,
                                headers=hdr)
                if r.status_code == 200:
                    out.append({"endpoint": ep, "ok": True, "code": 200, "detail": ""})
                    continue
                try:
                    why = (r.json() or {}).get("reason") or ""
                except ValueError:
                    why = r.text[:120]
                out.append({"endpoint": ep, "ok": False, "code": r.status_code, "detail": why,
                            "dead": r.status_code == 410 or why in ("BadDeviceToken", "Unregistered",
                                                                     "DeviceTokenNotForTopic")})
            except Exception as e:
                out.append({"endpoint": ep, "ok": False, "code": None, "detail": f"{type(e).__name__}: {e}"[:160]})
    finally:
        if own:
            client.close()
    return out


def send_live(token, env, body, priority=10, client=None):
    """One Live Activity push (start, update or end) to one activity or push-to-start token (liveact.py).
    Answers {ok, code, detail, dead}; never raises."""
    if not configured():
        return {"ok": False, "code": None, "detail": "Apple push isn't set up on the server (APNS_KEY)"}
    try:
        import httpx
        own = client is None
        client = client or httpx.Client(http2=True, timeout=15)
    except Exception as e:
        return {"ok": False, "code": None, "detail": f"{type(e).__name__}: {e}"[:160]}
    try:
        hdr = {"authorization": f"bearer {_jwt()}", "apns-topic": topic() + ".push-type.liveactivity",
               "apns-push-type": "liveactivity", "apns-priority": str(priority),
               "apns-expiration": str(int(time.time()) + 3600)}
        r = client.post(f"{HOSTS.get(env, HOSTS['production'])}/3/device/{token}",
                        content=json.dumps(body, separators=(",", ":")).encode(), headers=hdr)
        if r.status_code == 200:
            return {"ok": True, "code": 200, "detail": ""}
        try:
            why = (r.json() or {}).get("reason") or ""
        except ValueError:
            why = r.text[:120]
        return {"ok": False, "code": r.status_code, "detail": why,
                "dead": r.status_code == 410 or why in ("BadDeviceToken", "Unregistered", "DeviceTokenNotForTopic")}
    except Exception as e:
        return {"ok": False, "code": None, "detail": f"{type(e).__name__}: {e}"[:160]}
    finally:
        if own:
            client.close()
