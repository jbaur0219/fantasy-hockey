#!/usr/bin/env python3
"""
ALWAYS-ON SERVER: serves the app and keeps it fresh, in place of GitHub Pages + the GitHub Actions watcher.

What it does
  - Serves the published app (index.html, app.<code>.js/.css, data.json, version.json, icons, service worker).
  - Rebuilds with the same build.py, at the same moments as scheduler.py: morning (fresh by 9 AM ET), 4 hours before
    the first puck drop, at puck drop (the add-lock), and after the last game. The decisions are scheduler.py's own;
    only "start a build" and "was it already done" are swapped for local ones.
  - Rebuilds when you open the app and the data is more than STALE_MIN minutes old (POST /api/refresh). The open app
    already polls version.json, so it reloads itself when the new data lands.
  - The Refresh button and the Keep button call the same endpoint, so no GitHub token is needed.
  - Never lets a broken build replace a good page (the same publish check as the workflow: tools/publish_gate.py).
  - Sends the morning alert (the daily matchup update) at 11 AM ET (daily_tick), a reminder with the pre-game build when today's planned moves
    are still not made, and a "site is not updating" alert (when SEND_ALERTS=1).

Where things live (DATA_DIR, a persistent volume in production)
  live -> sites/<time>   the page being served (swapped in one step, so a visitor never sees a half-written build)
  plan_state.json, keep.json, cache/, history/   the build's memory; the code folder's copies are links to these
  runs.json              which builds ran (scheduler.py asks this instead of GitHub's run list)

Settings (environment variables)
  ESPN_S2, SWID          ESPN login cookies (ESPN_2 also accepted, the name the GitHub secret used)
  LEAGUE_ID, TEAM_ID, SEASON   read by analyze.py (defaults are in that file)
  PUSH_CONFIG            phone push keys, same JSON as the GitHub secret
  SEND_ALERTS=1          turn on push alerts (leave off while GitHub is still sending them)
  DATA_DIR               where state lives (default ./data; use the volume path in production)
  STALE_MIN=25           rebuild on open when the data is older than this many minutes (the background keeps it
                         under ~21 minutes from 7 AM to 1 AM ET, so this mostly matters overnight)
  FRESH_MIN=20           background rebuild when the data is older than this (checked every minute)
  RESEED_STATE=1         one-time: replace the saved state with the copy that came with this deploy
  FH_BUILD_CMD           test hook: run this instead of build.py
  OWNER_USER, OWNER_PASSWORD   the owner account, made (or its password updated) on boot; see auth.py
  ESPN_WRITES=0          turn off "Do it in ESPN" (the app's only write to ESPN; sign-in is always required)
  CREDS_KEY              Fernet key that encrypts each account's own ESPN sign-in (Connect ESPN, espn_link.py). Without
                         it a key is made on the volume (DATA_DIR/creds.key).
  TEAM_ID                the owner's team (default 1). A friend signed in with an account tied to another team in the
                         same league gets that team's own app (see "Friends' teams" below).
  SIGNUP_CAP             most accounts open sign-up may make (default 25). Open sign-up itself is the operator's switch
                         in Settings (Friends > Open sign-ups), off by default, and only works with AUTH=1.
  AUTH=1                 require sign-in for the app, its data and every API. Off (the default) the app works as
                         before; only the owner pages (/admin/backtest, /admin/lifetime, /admin/selfcheck, /admin/accuracy) need sign-in.
  BACKUP_ENDPOINT, BACKUP_BUCKET, BACKUP_KEY_ID, BACKUP_SECRET   nightly encrypted backup of the volume to off-site
                         storage (backup.py; needs CREDS_KEY too). Status: /admin/backups. An empty volume is restored
                         from the newest backup on boot (BACKUP_RESTORE=0 turns that off).
  SENTRY_DSN, BUILD_HEARTBEAT_URL   optional error reports and build heartbeat (monitor.py); off when unset.
  GET /health            tiny "is the server up" answer for an outside uptime check (Better Stack); no sign-in.
"""
import gzip
import json
import mimetypes
import os
import re
import shlex
import shutil
import subprocess
import sys
import threading
import time
from datetime import datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

import auth as AUTHM
import espn_link as ELM
import monitor as MON

# Friends' teams (rollout phase 1, 2026-12-10): friends in the owner's league each get the app for their own team.
#   - The owner makes an invite for a team (/admin/invite); the account it makes is tied to that team (auth.py).
#   - After each owner build goes live, the server builds every friend's team that was used in the last
#     FRIEND_IDLE_DAYS days (every team at the morning build), one at a time, reusing the owner build's ESPN answers
#     (netcache FH_SHARE): only that team's own lineups and claims are read again. The owner's login reads every team.
#   - Each friend's team keeps its own plan, Keep list and move log (DATA_DIR/teams/<league>-<id>/state, paths.py), its own live
#     page (teams/<league>-<id>/live) and its own alerts (only phones signed in to that team get them).
#   - "Do it in ESPN" and Autopilot on a friend's team use that friend's own ESPN login (Connect ESPN, /connect/espn,
#     espn_link.py), never the owner's. Without it a friend's app shows no ESPN buttons.
#   - Friends' teams build in their own line (team_loop, since 2026-12-16), so the owner's slot is free right away. One
#     build.py runs at a time (RUNNER) and the line never starts a team while an owner build runs or waits.
#   - A friend's Refresh, Keep tap or ESPN change rebuilds only that team, read straight from ESPN (not the owner's
#     team and every friend's). A Refresh within TEAM_AGAIN_S of the team's last build is answered "recent".
#   - A watchdog restarts a background worker that died and makes /health answer 503 if the update loop stalls.

CODE = Path(__file__).resolve().parent
DATA = Path(os.environ.get("DATA_DIR") or CODE / "data").resolve()
PORT = int(os.environ.get("PORT", "8080"))
STALE_MIN = float(os.environ.get("STALE_MIN", "25"))
CHECK_EVERY = int(os.environ.get("CHECK_EVERY", "600"))      # seconds between scheduler checks
TICK = int(os.environ.get("TICK", "60"))                     # seconds between keep-fresh / alert checks
SETTLE_S = int(os.environ.get("SETTLE_S", "600"))            # post-game builds wait for final stats to settle
BUILD_TIMEOUT = int(os.environ.get("BUILD_TIMEOUT", "1200"))
STALE_ALERT_H = 14
SEND_ALERTS = os.environ.get("SEND_ALERTS", "") == "1"
AUTH_ON = os.environ.get("AUTH", "") == "1"
OWNER_TEAM = int(os.environ.get("TEAM_ID") or 1)
# The operator's league. Friends' teams are in it; every team folder is named by league and team (teams/<league>-<team>)
# so a team from a second league never lands in the same folder.
HOME = {"platform": os.environ.get("PLATFORM") or "espn", "league": os.environ.get("LEAGUE_ID") or "557638258",
        "season": os.environ.get("SEASON") or "2027", "team": str(OWNER_TEAM)}
AU = AUTHM.Auth(DATA, home=HOME)
EL = ELM.Links(DATA)                        # each account's own ESPN sign-in, encrypted (espn_link.py)
ELM._DEFAULT = EL                            # espn_link.cookies_for (builds of other leagues) reads the same store
BUILD_CMD = shlex.split(os.environ.get("FH_BUILD_CMD", "")) or [sys.executable, str(CODE / "build.py")]
PERSIST = ("plan_state.json", "keep.json", "cache", "history")
LIVE = DATA / "live"
RUNS = DATA / "runs.json"
TEAMS = DATA / "teams"
FRIEND_IDLE_DAYS = 7                        # a friend's team not opened in this long is built only in the morning
FRIEND_MAX = 15
SIGNUP_CAP = int(os.environ.get("SIGNUP_CAP") or 25)

LOCK = threading.Lock()
PUB = threading.RLock()                     # one publish at a time (full builds and quick app-code updates)
ST = {"building": None, "queued": None, "pending": {}, "last_start": 0.0, "last_error": None, "alerted_day": None,
      "login": False, "login_alert_day": None, "held_alert_at": 0.0, "morning_at": 0.0, "reminded_day": None,
      "team_keep": {}, "team_want": set(), "team_reminded": {}, "team_why": {},
      "fail_streak": 0, "fail_alert_at": 0.0,
      "team_q": [], "team_fresh": set(), "team_reason": {}, "team_building": None, "team_started": {},
      "tick_at": time.time(), "stall_said": False}
RUNNER = threading.Lock()                   # one build.py at a time (owner's or a team's): same memory as before
TEAM_EV = threading.Event()                 # wakes the team line (team_loop)
TEAM_AGAIN_S = 20                           # a team's Refresh this soon after its last build started: "recent"
LOOP_STALL_S = 15 * 60                      # the update loop hasn't ticked in this long: /health says so (503)
FAIL_ALERT_AFTER = 3                        # failed builds in a row before the "updates are failing" push
GZ = {}
ET = None


def et_now():
    global ET
    if ET is None:
        from zoneinfo import ZoneInfo
        ET = ZoneInfo("America/New_York")
    return datetime.now(ET)


def log(msg):
    print(f"[server {et_now():%m-%d %H:%M:%S} ET] {msg}", flush=True)
    if any(w in msg for w in ERR_WORDS):
        note_error(msg)


# Ryft Control's Errors row (control.py): the last problems the server logged, kept on the volume so a restart doesn't
# hide them. Only log lines that say something went wrong; the first line of each, at most 40 kept.
ERR_WORDS = ("FAILED", "failed", "crashed", "NOT sent", "HELD BACK", "stalled", "expired")
ERR_KEEP = 40
BOOT_AT = time.time()
_ERRS = {"rows": None}
_ERR_LOCK = threading.Lock()
BRIEF_LOCK = threading.Lock()                # brief_seen.json: one Got it write at a time


def note_error(text):
    try:
        with _ERR_LOCK:
            f = DATA / "recent_errors.json"
            if _ERRS["rows"] is None:
                _ERRS["rows"] = read_json(f, []) or []
            rows = _ERRS["rows"]
            rows.append({"at": int(time.time()), "text": str(text).strip().splitlines()[0][:300]})
            del rows[:-ERR_KEEP]
            write_atomic(f, json.dumps(rows))
    except Exception:
        pass                                     # never let the error list break the thing that failed


def recent_errors():
    with _ERR_LOCK:
        if _ERRS["rows"] is None:
            _ERRS["rows"] = read_json(DATA / "recent_errors.json", []) or []
        return list(_ERRS["rows"])


def write_atomic(path, text):
    """Write a whole file or nothing: a crash halfway never leaves a broken file behind (phones, alert key, runs)."""
    path = Path(path)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)


def read_json(path, default=None):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except Exception:
        return default


# ---------------------------------------------------------------- state on the volume
def seed_state():
    """The build keeps its memory in files next to the code. Move them onto the volume and leave links behind."""
    DATA.mkdir(parents=True, exist_ok=True)
    reseed = os.environ.get("RESEED_STATE") == "1"
    for name in PERSIST:
        src, dst = CODE / name, DATA / name
        if src.is_symlink():
            continue
        if src.exists() and (reseed or not dst.exists()):
            if dst.is_dir():
                shutil.rmtree(dst)
            elif dst.exists():
                dst.unlink()
            shutil.copytree(src, dst) if src.is_dir() else shutil.copy2(src, dst)
            log(f"state: {name} {'replaced from this deploy' if reseed else 'seeded from this deploy'}")
        if name in ("cache", "history"):
            dst.mkdir(exist_ok=True)
        if src.is_dir():
            shutil.rmtree(src)
        elif src.exists():
            src.unlink()
        src.symlink_to(dst)


def load_runs():
    return read_json(RUNS, []) or []


def save_runs(runs):
    write_atomic(RUNS, json.dumps(runs[-200:]))


def tkey(team, league=None):
    """A team's folder name: '<league>-<team>' (the operator's league unless another is named). A team outside the
    operator's league is already a folder name (okey)."""
    if isinstance(team, str) and not team.isdigit():
        return team
    return f"{league or HOME['league']}-{int(team)}"


def is_home(ref):
    """Is this team ({platform, league, team}) in the operator's league (built on the owner build's ESPN answers)?"""
    if not ref:
        return False
    if not ref.get("league"):                         # a team with no league is in the operator's (auth.team_of)
        return True
    return (ref.get("platform") or "espn") == HOME["platform"] and str(ref.get("league")) == HOME["league"]


def okey(ref):
    """Folder name of a team outside the operator's league: '<league>-<team>' for ESPN (the same shape as a home team,
    so a league joined later finds its folders), '<platform>-<league>-<team>' for any other platform."""
    pf = (ref.get("platform") or "espn").lower()
    raw = f"{ref.get('league')}-{ref.get('team')}" if pf == "espn" else f"{pf}-{ref.get('league')}-{ref.get('team')}"
    return re.sub(r"[^A-Za-z0-9._-]", "_", raw)[:120]


BRIEF_SEEN = "brief_seen.json"


def brief_seen(team, name):
    """What this person has seen of today's brief ({"d": ET date, "s": ["kind:id", ...]}), so Got it holds on every
    device (web app and iPhone app) and survives iOS clearing the app's page storage."""
    st = read_json(tdir(team) / BRIEF_SEEN, {}) or {}
    v = st.get(str(name or "")) if isinstance(st, dict) else None
    return v if isinstance(v, dict) and isinstance(v.get("d"), str) and isinstance(v.get("s"), list) else None


def brief_seen_save(team, name, body):
    """Got it on the brief: same day adds to what was seen, a newer day replaces it, an older day is ignored."""
    d, s = body.get("d"), body.get("s")
    if not isinstance(d, str) or not re.fullmatch(r"\d{4}-\d\d-\d\d", d) or not isinstance(s, list):
        return {"ok": False, "error": "bad request"}
    s = [str(x)[:40] for x in s if isinstance(x, (str, int))][:20]
    path = tdir(team) / BRIEF_SEEN
    with BRIEF_LOCK:
        st = read_json(path, {}) or {}
        if not isinstance(st, dict):
            st = {}
        key = str(name or "")
        cur = st.get(key) if isinstance(st.get(key), dict) else None
        if cur and cur.get("d") == d:
            s = list(dict.fromkeys(list(cur.get("s") or []) + s))[:20]
        elif cur and str(cur.get("d") or "") > d:
            return {"ok": True, "brief": cur}
        st[key] = {"d": d, "s": s}
        path.parent.mkdir(parents=True, exist_ok=True)
        write_atomic(path, json.dumps(st))
    return {"ok": True, "brief": st[key]}


def tdir(team=None):
    """Where a team's own server files live: the operator's straight in DATA_DIR (as always), a friend's in
    teams/<league>-<team>."""
    return DATA if team is None else TEAMS / tkey(team)


def migrate_team_dirs():
    """Folders from before 2026-12-10 were teams/<team>: rename them teams/<league>-<team> and point their live page at
    the moved copy. Safe to run every boot."""
    if not TEAMS.is_dir():
        return 0
    n = 0
    for old in list(TEAMS.iterdir()):
        if not old.name.isdigit():
            continue
        new = TEAMS / tkey(int(old.name))
        if new.exists():
            log(f"team folder {old.name}: {new.name} already exists, left as is")
            continue
        os.replace(old, new)
        link = new / "live"
        if link.is_symlink():
            dest = new / "sites" / Path(os.readlink(link)).name
            tmp = new / ".live_tmp"
            if tmp.is_symlink() or tmp.exists():
                tmp.unlink()
            tmp.symlink_to(dest)
            os.replace(tmp, link)
        n += 1
    return n


def live_dir(team=None):
    link = LIVE if team is None else tdir(team) / "live"
    try:
        return link.resolve() if link.exists() else None
    except OSError:
        return None


def other_live_teams():
    """Teams outside the operator's league that have a live page (their folder names)."""
    try:
        pre = HOME["league"] + "-"
        return sorted(p.name for p in TEAMS.iterdir() if not p.name.startswith(pre) and live_dir(p.name))
    except OSError:
        return []


def friend_live_teams():
    """Friends' teams that have a live page."""
    try:
        pre = HOME["league"] + "-"
        ts = [p.name[len(pre):] for p in TEAMS.iterdir() if p.name.startswith(pre)]
        return sorted(int(t) for t in ts if t.isdigit() and live_dir(int(t)))
    except OSError:
        return []


def data_age_min(team=None):
    d = live_dir(team)
    if not d:
        return None
    at = (read_json(d / "health.json", {}) or {}).get("at")
    if not at:
        v = (read_json(d / "version.json", {}) or {}).get("data")
        at = v
    if not at:
        at = (d / "index.html").stat().st_mtime * 1000
    return max(0.0, (time.time() * 1000 - at) / 60000)


# ---------------------------------------------------------------- phone alerts (server-managed)
def _b64u(b):
    import base64
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode()


def vapid():
    """Alert keys live on the volume. Made once, so phones never need a pasted code."""
    f = DATA / "vapid.json"
    try:
        v = json.loads(f.read_text(encoding="utf-8"))
        if v.get("private") and v.get("public"):
            return v
    except Exception:
        pass
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    k = ec.generate_private_key(ec.SECP256R1())
    raw = k.private_numbers().private_value.to_bytes(32, "big")
    pub = k.public_key().public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
    v = {"private": _b64u(raw), "public": _b64u(pub)}
    write_atomic(f, json.dumps(v))
    log("made a new alert key (phones re-link by themselves the next time the app opens)")
    return v


def load_subs():
    try:
        return json.loads((DATA / "subs.json").read_text(encoding="utf-8"))
    except Exception:
        return []


def app_sub(sub):
    """The iPhone app's phone code ({"apns": <device token>, "env"}) as a subs.json row, or None."""
    import apns
    if not isinstance(sub, dict) or not apns.valid_token(sub.get("apns")):
        return None
    tok = str(sub["apns"]).lower()
    return {"endpoint": "apns:" + tok, "apns": tok, "env": "sandbox" if sub.get("env") == "sandbox" else "production",
            "keys": {}}


def add_sub(sub, user=None):
    native = app_sub(sub)
    if native:
        sub = native
    elif not isinstance(sub, dict) or not str(sub.get("endpoint", "")).startswith("https://") \
            or not isinstance(sub.get("keys"), dict) or len(sub["endpoint"]) > 1000:
        return False
    with LOCK:
        old = {s.get("endpoint"): s for s in load_subs()}
        welcomed = bool(old.get(sub["endpoint"], {}).get("welcome_ok"))   # only a push that went through counts
        subs = [s for s in old.values() if s.get("endpoint") != sub["endpoint"]]
        if native and user:                      # the iPhone app replaces this person's Home Screen web app alerts,
            subs = [s for s in subs if s.get("user") != user or s.get("apns")      # which iPhone labels "from Ryft"
                    or not str(s.get("endpoint", "")).startswith(APPLE_WEB_PUSH)]   # (user, 2026-12-18)
        row = {"endpoint": sub["endpoint"], "keys": {k: str(v)[:200] for k, v in sub["keys"].items()
                                                     if k in ("p256dh", "auth")}, "welcome_ok": welcomed}
        if native:
            row.update(apns=native["apns"], env=native["env"])
        if user:
            row["user"] = user                   # whose phone: it gets that account's team's alerts (subs_for)
        elif old.get(sub["endpoint"], {}).get("user"):
            # linked again while signed out: still that person's phone. Dropping the name would send a friend's phone
            # the owner's alerts (lineup and moves) from then on (security review 2026-12-10).
            row["user"] = old[sub["endpoint"]]["user"]
        subs.append(row)
        write_atomic(DATA / "subs.json", json.dumps(subs[-20:]))
    log(f"phone linked for alerts ({len(subs[-20:])} total)")
    if not welcomed:
        threading.Thread(target=welcome, args=(sub["endpoint"],), daemon=True).start()
    return True


ALERT_LOG = DATA / "alert_log.json"


def _short(endpoint):
    return "..." + str(endpoint)[-10:]


def record_sends(title, results, kind="alert"):
    """Keep the last 20 pushes and what each phone's push service answered, so a silent phone can be diagnosed."""
    with LOCK:
        try:
            rows = json.loads(ALERT_LOG.read_text(encoding="utf-8"))
        except Exception:
            rows = []
        rows.append({"at": int(time.time()), "kind": kind, "title": str(title)[:80],
                     "phones": [{"phone": _short(r["endpoint"]), "ok": r["ok"], "code": r["code"],
                                 "detail": r["detail"]} for r in results]})
        write_atomic(ALERT_LOG, json.dumps(rows[-20:]))
    for r in results:
        log(f"push '{str(title)[:50]}' to {_short(r['endpoint'])}: "
            + ("sent" if r["ok"] else f"FAILED {r['code']} {r['detail']}"))


def signups():
    """Open sign-up (no invite): {"open", "cap", "used"}. The operator's switch in Settings, off until turned on, and
    never open while sign-in isn't required (AUTH off would show the owner's app to anyone)."""
    st = read_json(DATA / "signups.json") or {}
    return {"open": bool(st.get("open")) and AUTH_ON, "cap": SIGNUP_CAP, "used": AU.open_count(), "auth": AUTH_ON}


def subs_for(team=None):
    """The phones that get a team's alerts: phones signed in to a friend's team get that team's; every other phone (the
    owner, members with no team, phones linked before sign-in) gets the owner's, as before."""
    try:
        users = AU.users()
    except Exception:
        users = {}
    def sees(u):
        if AUTHM.is_open_signup(u) and not AUTHM.teams_of(u):
            return "-"                                  # an open sign-up with no team gets no one's alerts
        act = AUTHM.active_ref(u, HOME)
        return okey(act) if act and not is_home(act) else AUTHM.team_of(u, HOME["league"])
    return [s for s in load_subs() if sees(users.get(s.get("user"))) == team]


APPLE_WEB_PUSH = "https://web.push.apple.com/"


def one_per_phone(subs):
    """Each alert arrives once per phone (user, 2026-12-18: the 11 AM update and a line promotion came twice, once from
    the Ryft app and once "from Ryft", the old Home Screen web app still linked on the same iPhone). Once a person has
    the iPhone app linked, their Apple web-push links stand down: the app is the phone. Phones linked before sign-in
    (no user) go to the owner's alerts, so they stand down when the owner has the app. Other browsers (Chrome,
    Android) keep their alerts."""
    app_users = {s.get("user") for s in subs if s.get("apns")}
    if not app_users:
        return subs
    return [s for s in subs if s.get("apns") or not str(s.get("endpoint", "")).startswith(APPLE_WEB_PUSH)
            or (s.get("user") not in app_users and s.get("user") is not None)]


def push_to(subs, payload, kind="alert"):
    """Send to these phones now. Phones whose alert link the phone maker says is gone are forgotten (the app links the
    phone again by itself next time it opens). Returns the per-phone results."""
    if not subs:
        log("push skipped: no phone is linked yet")
        return []
    import notify as N
    import apns
    subs = one_per_phone(subs)
    web, app = [s for s in subs if not s.get("apns")], [s for s in subs if s.get("apns")]
    res = []
    try:
        if web:
            res += N.send({"vapid_private": vapid()["private"], "subscriptions": web}, payload)
        if app:                                                  # the iPhone app: straight to Apple (apns.py)
            res += apns.send(app, payload)
    except Exception as e:                                       # never let an alert break a build
        log(f"push crashed: {type(e).__name__}: {e}")
        return res
    record_sends(payload.get("title", ""), res, kind)
    dead = {r["endpoint"] for r in res if r.get("dead")}
    if dead:
        with LOCK:
            write_atomic(DATA / "subs.json", json.dumps([x for x in load_subs() if x.get("endpoint") not in dead]))
    return res


def welcome(endpoint):
    """One confirmation push per phone, so you know alerts really work. Only a push that went through counts: a failed
    one is tried again the next time the app opens (it used to be marked done even when it failed)."""
    try:
        mine = [x for x in load_subs() if x.get("endpoint") == endpoint]
        res = push_to(mine, {"title": "Alerts are on", "body": "Your Ryft alerts will show up here.",
                             "url": "./", "tag": "fh-welcome"}, "welcome")
        if res and all(r["ok"] for r in res):
            with LOCK:
                subs = load_subs()
                for x in subs:
                    if x.get("endpoint") == endpoint:
                        x["welcome_ok"] = True
                write_atomic(DATA / "subs.json", json.dumps(subs))
    except Exception as e:
        log(f"welcome push failed: {e}")


# ---------------------------------------------------------------- building
def notify(payload_file, team=None):
    if not SEND_ALERTS:
        log("alert skipped (SEND_ALERTS is off)")
        return
    try:
        push_to(subs_for(team), json.loads(Path(payload_file).read_text(encoding="utf-8")))
    except Exception as e:
        log(f"alert failed: {e}")


def alert(title, body, tag="fh-health", team=None):
    f = tdir(team) / "alert.json"
    write_atomic(f, json.dumps({"title": title, "body": body, "url": "./", "tag": tag}))
    notify(f, team)



def alerts_info(team=None):
    """What the app needs to tell you why alerts are quiet: phones linked, whether the switch is on, the last pushes.
    Only the phones that get this team's alerts, and only pushes that went to them: a friend never sees the owner's
    alert titles (they name his moves), and the other way round (security review 2026-12-10)."""
    try:
        rows = json.loads(ALERT_LOG.read_text(encoding="utf-8"))
    except Exception:
        rows = []
    subs = subs_for(team)
    mine = {_short(s.get("endpoint")) for s in subs}
    rows = [dict(r, phones=[x for x in r.get("phones") or [] if x.get("phone") in mine]) for r in rows]
    rows = [r for r in rows if r["phones"]]
    return {"on": SEND_ALERTS, "phones": len(subs), "recent": rows[-5:]}


TEST = {"at": 0.0}


def send_test(team=None):
    """A test push, on demand (once every 20 s), to the phones that get this team's alerts: a friend's test reaches
    their own phone, never the owner's (it used to go to every linked phone). Works even with SEND_ALERTS off, so you
    can tell a broken phone link from a switched-off morning alert. Says plainly what each phone's push service
    answered."""
    if time.time() - TEST["at"] < 20:
        return {"ok": False, "why": "wait a few seconds", **alerts_info(team)}
    TEST["at"] = time.time()
    subs = subs_for(team)
    if not subs:
        return {"ok": False, "why": "no phone is linked to the server yet", **alerts_info(team)}
    res = push_to(subs, {"title": "Test alert", "body": "If you can read this, alerts work on this phone.",
                         "url": "./", "tag": "fh-test"}, "test")
    return {"ok": bool(res) and all(r["ok"] for r in res), "sent": sum(r["ok"] for r in res), "of": len(res),
            "errors": [f"{r['code']} {r['detail']}" for r in res if not r["ok"]], **alerts_info(team)}


LOGIN_SIGNS = ("rejected your login cookies", "Missing login cookies")


def login_failed(tail):
    """ESPN turned the cookies down: builds cannot work until ESPN_S2 / SWID are replaced in Railway."""
    if not any(x in tail for x in LOGIN_SIGNS):
        return
    ST["login"] = True
    ST["last_error"] = "ESPN sign-in expired: update ESPN_S2 and SWID in Railway Variables"
    day = et_now().date()
    if ST["login_alert_day"] != day:
        ST["login_alert_day"] = day
        alert("ESPN sign-in expired",
              "Updates are paused. Copy fresh ESPN_S2 and SWID cookies into Railway (Variables). "
              "The app keeps showing the last update until then.")


def build_failed(reason, code, tail):
    """Tell the owner when updates keep failing, long before the 14-hour "not updating" alert: a failed morning build
    at once, any other build after FAIL_ALERT_AFTER failures in a row. At most one push every 6 hours; an expired ESPN
    sign-in has its own alert. Every failure also goes to Sentry when SENTRY_DSN is set."""
    ST["fail_streak"] += 1
    MON.message(f"Build failed: {reason.split(' ')[0]} (exit {code})", key=f"build:{code}",
                reason=reason, streak=ST["fail_streak"], log_tail=tail[-1200:])
    if ST["login"] or time.time() - ST["fail_alert_at"] < 6 * 3600:
        return False
    if not (reason.startswith("morning") or ST["fail_streak"] >= FAIL_ALERT_AFTER):
        return False
    ST["fail_alert_at"] = time.time()
    what = "This morning's update" if reason.startswith("morning") else f"The last {ST['fail_streak']} updates"
    alert("Updates are failing",
          f"{what} failed, so the app is still showing the earlier data. It keeps trying by itself. "
          "If it lasts, check the Railway logs.")
    return True


def gate(site, team=None):
    """(publish?, reason) using the same rule as the workflow's publish check."""
    sys.path.insert(0, str(CODE / "tools"))
    import publish_gate as G
    new = read_json(site / "health.json")
    if new is None:
        return True, "no health file from the build", None
    ld = live_dir(team)
    live = read_json(ld / "health.json") if ld else None
    publish, why = G.decide(new, live if G.degraded(new) else None, int(time.time() * 1000))
    if not publish:
        held = {"title": "Kept the last good update",
                "body": f"The latest update was missing {G.what_failed(new)}, so the app is still showing the earlier "
                        "one. It will try again at the next scheduled update.", "url": "./", "tag": "fh-health"}
        return False, why, held
    return True, why, None


def publish(site, team=None):
    with PUB:
        _publish(site, team)


APP_KEEP = 8   # how many earlier app code versions stay downloadable


def carry_app_files(old, site, keep=APP_KEEP):
    """Copy the earlier versions' app.<code>.js/.css from the live folder into the new one (newest `keep` versions).
    A phone can come back from the background with an older copy of the page (iOS, or the offline copy in the service
    worker) that asks for app.<old>.js. If that file is gone, the page is an empty shell with only the footer
    (user, 2026-11-28 2:25 AM, after switching to Snapchat and back). The old code then loads, sees new code is live
    and updates itself at the next quiet moment."""
    if not old or not old.is_dir():
        return
    have = {p.name for p in site.glob("app.*")}
    vers = {}
    for p in list(old.glob("app.*.js")) + list(old.glob("app.*.css")):
        parts = p.name.split(".")
        if len(parts) == 3:
            vers.setdefault(parts[1], []).append(p)
    newest = sorted(vers.items(), key=lambda kv: max(f.stat().st_mtime for f in kv[1]), reverse=True)[:keep]
    for _, files in newest:
        for f in files:
            if f.name not in have:
                try:
                    shutil.copy2(f, site / f.name)
                except OSError:
                    pass


def _publish(site, team=None):
    try:
        carry_app_files(live_dir(team), Path(site))
    except Exception as e:                    # never block going live over this
        log(f"could not keep the earlier app files: {e}")
    base = tdir(team)
    sites = base / "sites"
    sites.mkdir(parents=True, exist_ok=True)
    dest = sites / str(int(time.time() * 1000))
    shutil.move(str(site), str(dest))
    tmp = base / ".live_tmp"
    if tmp.is_symlink() or tmp.exists():
        tmp.unlink()
    tmp.symlink_to(dest)
    os.replace(tmp, LIVE if team is None else base / "live")                      # one atomic step: visitors get the old page or the new one, never a mix
    GZ.clear()
    for old in sorted(sites.iterdir(), key=lambda p: p.name)[:-3]:
        shutil.rmtree(old, ignore_errors=True)


def injury_alerts_for(work, team=None):
    """Push once for each player who has just become OUT / IR / suspended on your roster. The very first build only
    records who is already hurt, so turning this on never fires a burst of old news. A player who gets healthy and is
    hurt again alerts again."""
    try:
        cur = read_json(work / "injury_state.json")
        if not isinstance(cur, dict):
            return
        seen_f = tdir(team) / "injury_seen.json"
        seen = read_json(seen_f)
        write_atomic(seen_f, json.dumps(sorted(cur)))
        if seen is None:
            log(f"injury alerts: started with {len(cur)} player(s) already hurt")
            return
        for pid in sorted(set(cur) - set(seen)):
            log(f"injury alert: {cur[pid]['title']} | {cur[pid]['body']}")
            f = tdir(team) / "injury_alert.json"
            write_atomic(f, json.dumps(lv_payload(cur[pid], alert_level(team))))
            notify(f, team)
    except Exception as e:                                        # an extra: never fail a build over it
        log(f"injury alerts skipped: {type(e).__name__}: {e}")


SWING = 0.15                 # win chance has to move this much (15 points) since the last look to send a swing alert
SWING_MAX_PER_DAY = 3


PROMO_HOURS = (9, 22)        # line-promotion pushes only go out 9 AM to 10 PM Eastern, and never before the daily update
TIERS = ("top line", "second line", "third line", "fourth line", "top pair", "second pair", "third pair")


def promo_move(old, x):
    """What changed, said once and short (user, 2026-12-18: "is now on the top pair and first power-play unit, up from
    the top pair and second power-play unit" read like nothing moved): "Now on the first power-play unit, still on the
    top pair", "Now on the second line and first power-play unit, up from the third line". old: the last build's
    [top, role, tier, power-play unit]."""
    otier, opp = (old[2], old[3]) if len(old) >= 4 else (None, None)
    tier, pp = x.get("tier"), x.get("pp")
    if len(old) < 4 or (tier is None and pp is None):            # roles saved before tiers were kept
        was = old[1] if len(old) > 1 else None
        return f"Now on the {x['role']}" + (f", up from the {was}" if was and was not in ("no line role", x["role"])
                                            else "")
    rank = lambda t: TIERS.index(t) if t in TIERS else 99
    line_up = bool(tier) and rank(tier) < rank(otier)
    pp_up = pp == 1 and opp != 1
    if line_up:
        return (f"Now on the {tier}{' and first power-play unit' if pp_up else ''}"
                + (f", up from the {otier}" if otier else "") + (", still on the first power-play unit"
                                                                  if pp == 1 and not pp_up else ""))
    if pp_up:
        return "Now on the first power-play unit" + (f", still on the {tier}" if tier else "")
    return f"Now on the {x['role']}"


PROMO_AGAIN_DAYS = 21        # the same player is never pushed twice within three weeks
ALERT_PREFS = "alert_prefs.json"


DAILY_HOURS = (8, 9, 10, 11, 12, 13, 14)   # Settings > Alerts > Daily update: when the morning push may arrive
# Brief time (user, 2026-12-18: "we need better options for when should i brief. Maybe like 9, 11, 2 hours before game
# start, or custom?"): a set time (BRIEF_FIRST to BRIEF_LAST, quarter hours), or a lead before the day's first puck drop.
BRIEF_FIRST, BRIEF_LAST, BRIEF_MINS = 6, 17, (0, 15, 30, 45)
BRIEF_PRE = (60, 90, 120, 180)


def alert_prefs(team=None):
    """Settings > Alerts switches for this team. Line promotions are on unless turned off; the daily update comes at
    the hour picked in Settings (user, 2026-12-16: "a choice of when the daily alert arrives"), 11 AM unless changed."""
    st = read_json(tdir(team) / ALERT_PREFS, {}) or {}
    hr, mn, pre = st.get("hour"), st.get("min"), st.get("pre")
    ok = isinstance(hr, int) and BRIEF_FIRST <= hr <= BRIEF_LAST and mn in BRIEF_MINS
    return {"promo": st.get("promo", True) is not False, "hour": hr if ok or hr in DAILY_HOURS else DAILY_HOUR,
            "min": mn if ok else 0, "pre": pre if pre in BRIEF_PRE else None,
            "lvl": st.get("lvl") if st.get("lvl") in LEVELS else "coach"}


def brief_label(p):
    """'9 AM', '10:30 AM', 'Noon' or '2 hrs before games': the brief time as Settings and Ryft Control show it."""
    if p.get("pre"):
        h = p["pre"] / 60
        return f"{h:g} hr{'s' if h != 1 else ''} before games"
    hr, mn = p.get("hour", DAILY_HOUR), p.get("min") or 0
    if hr == 12 and not mn:
        return "Noon"
    return f"{(hr % 12) or 12}{f':{mn:02d}' if mn else ''} {'AM' if hr < 12 else 'PM'}"

LEVELS = ("scout", "coach", "auto")


def alert_level(team=None):
    """Which help level a team's pushes are written for (user, 2026-12-18: Scout is for "the diehards that dont want ryft
    to do everything for them"; Coach and Autopilot get the accommodating features). Autopilot is its real switch here;
    Scout and Coach are the level the phone last picked (Settings, the welcome), sent with /api/alerts/prefs."""
    try:
        if ESPN_WRITES and autopilot_state(team)["on"]:
            return "auto"
    except Exception:
        pass
    return "scout" if alert_prefs(team)["lvl"] == "scout" else "coach"


def lv_payload(pl, lvl):
    """A push as its help level hears it: the build writes Coach's text plus, under "lv", Scout's (facts, no pick) and
    Autopilot's. Only title and body change; everything else (tag, url, badge) stays."""
    out = {k: v for k, v in (pl or {}).items() if k != "lv"}
    v = ((pl or {}).get("lv") or {}).get(lvl)
    if isinstance(v, dict):
        out.update({k: x for k, x in v.items() if k in ("title", "body") and x})
    return out


def auto_receipt(team=None, fix=None, now=None):
    """Autopilot's line in the daily update: what it already set today ("Done for you: Start Kulich for Nazar."), or,
    when it couldn't, the fix still to make."""
    import autopilot as AP
    day = AP.et_date((now or et_now()).timestamp() * 1000)
    done = [r.get("what") for r in autopilot_state(team)["runs"] if r.get("day") == day and r.get("ok") and r.get("what")]
    if done:
        return "Done for you: " + "; ".join(done[-2:]) + "."
    if fix:
        return "Still to fix: " + "; ".join(fix)
    return None


def promo_alert(pr, seen, team=None, quiet=False):
    """One push when a good free agent moves up to a top-six line or the first power-play unit (user, 2026-12-11).
    Written as discovery, not an order: who he is, his new role and why he's interesting, and the call stays yours
    (Jack: the game plan "takes out alot of the wonder about adding free agents"). Rare by design: a role change is
    only seen against the last build's roles (the first look just records them), the player must be among the best
    free agents left (build.promo_state), not already in your game plan, at most one push a day, never the same player
    twice in three weeks, only in the daytime, and only with the Settings switch on (roles are still tracked while
    it's off, so turning it back on never pushes an old promotion)."""
    if not pr or not isinstance(pr.get("fa"), dict):
        return
    now = et_now()
    if quiet or not PROMO_HOURS[0] <= now.hour < PROMO_HOURS[1]:
        return                                   # leave the old roles: a night promotion goes out after the daily update
    today = now.strftime("%Y-%m-%d")
    base, sent = seen.get("roles"), {}
    for pid, d in (seen.get("promo_sent") or {}).items():              # forget pushes older than three weeks
        try:
            if (now.date() - datetime.strptime(d, "%Y-%m-%d").date()).days < PROMO_AGAIN_DAYS:
                sent[pid] = d
        except (TypeError, ValueError):
            pass
    fa = pr["fa"]
    if isinstance(base, dict) and seen.get("promo_day") != today and alert_prefs(team)["promo"]:
        up = [(pid, x) for pid, x in fa.items() if x.get("top") and pid in base and not base[pid][0]
              and x.get("ok") and not x.get("plan") and not x.get("drp") and pid not in sent]
        if up:
            pid, x = max(up, key=lambda kv: kv[1].get("out") or 0)
            facts = [f"Free agent ({x['tm']} {x['pos']})"]     # two short lines (user, 2026-12-18: "hard to look at")
            if x.get("own") is not None:
                facts.append(f"{x['own']:.0f}% rostered")
            if x.get("g7"):
                facts.append(f"{x['g7']} game{'s' if x['g7'] != 1 else ''} in 7 days")
            alert(f"{x['n']} moves up", f"{promo_move(base[pid], x)}. " + ", ".join(facts) + ".", "fh-promo", team)
            sent[pid] = today
            seen["promo_day"] = today
    seen["roles"] = {pid: [bool(x.get("top")), x.get("role"), x.get("tier"), x.get("pp")] for pid, x in fa.items()}
    seen["promo_sent"] = sent


DAILY_HOUR = 11           # the morning push (daily matchup update) goes out at 11 AM Eastern (user, 2026-12-13: "make it
DAILY_LEAD_MIN = 90       # for like 11am"), or 90 minutes before the day's first puck drop when that comes earlier,
DAILY_LAST_HOUR = 18      # and never after 6 PM (a server that was down all day skips it rather than send old news)
DAILY_FILE = "daily_push.json"
DAILY_SENT = "daily_sent.json"


def daily_keep(work, team=None):
    """After each published build: keep that build's morning text for the 11 AM push, so it carries the newest
    score and plan (a build at 10:30 beats the 9 AM one)."""
    p = work / "notify_payload.json"
    if not p.exists():
        return
    try:
        write_atomic(tdir(team) / DAILY_FILE, json.dumps({"team": team, "p": json.loads(p.read_text(encoding="utf-8"))}))
    except Exception as e:
        log(f"daily push not kept: {type(e).__name__}: {e}")


def _pref(hour):
    """daily_at/daily_due take the team's alert_prefs (or, as before, just an hour)."""
    return hour if isinstance(hour, dict) else {"hour": DAILY_HOUR if hour is None else hour, "min": 0, "pre": None}


def _lock(pl, now):
    """Today's first puck drop as a datetime, or None."""
    if isinstance(pl, dict) and pl.get("day") == now.strftime("%Y-%m-%d") and pl.get("lock"):
        return datetime.fromtimestamp(pl["lock"] / 1000, now.tzinfo)
    return None


def daily_due(pl, now, hour=None):
    """Is this morning text due now? It must be today's; due at the team's chosen time (DAILY_HOUR unless changed in
    Settings), or DAILY_LEAD_MIN before an earlier first puck; never after DAILY_LAST_HOUR. "N hrs before games" is due
    that long before the first puck, and good until the puck drops (a 10 PM night brings it at 8)."""
    if not isinstance(pl, dict) or pl.get("day") != now.strftime("%Y-%m-%d"):
        return False
    p, lock = _pref(hour), _lock(pl, now)
    if p.get("pre") and lock:
        if now >= lock:
            return False
    elif now.hour >= DAILY_LAST_HOUR:
        return False
    return now >= daily_at(pl, now, hour)


def daily_at(pl, now, hour=None):
    """When today's daily update is due: the time picked in Settings, or DAILY_LEAD_MIN before an earlier first puck;
    with "N hrs before games", N hours before the first puck (DAILY_HOUR on a day with no games)."""
    p, lock = _pref(hour), _lock(pl, now)
    if p.get("pre") and lock:
        return lock - timedelta(minutes=p["pre"])
    due = now.replace(hour=p.get("hour") or DAILY_HOUR, minute=0 if p.get("pre") else (p.get("min") or 0),
                      second=0, microsecond=0)
    if p.get("pre"):
        due = due.replace(hour=DAILY_HOUR)
    if lock:
        due = min(due, lock - timedelta(minutes=DAILY_LEAD_MIN))
    return due


def daily_went(team=None, now=None):
    """Has today's daily update gone out to this team?"""
    now = now or et_now()
    return (read_json(DATA / DAILY_SENT, {}) or {}).get("owner" if team is None else tkey(team)) == now.strftime("%Y-%m-%d")


def alerts_open(team=None, now=None):
    """Ryft stays quiet until your daily update (user, 2026-12-18: "I am signed up for notifications at 11am. But got all
    these at like 9:20"). Nothing that can wait goes out before it: the update itself, lineup fixes (they ride in it),
    line promotions, move reminders and playoff-trade pushes. Open once today's update has gone out or its time has
    passed (the hour picked in Settings, or 90 minutes before an earlier first puck). Injury news is the one exception:
    it can change what you do before puck drop, so it goes out as fast as ESPN has it."""
    now = now or et_now()
    if daily_went(team, now):
        return True
    rec = read_json(tdir(team) / DAILY_FILE)
    return now >= daily_at(rec.get("p") if isinstance(rec, dict) else None, now, alert_prefs(team))


def daily_send(team, now=None):
    """Send a team's daily update if it is due and hasn't gone out today. True when it went out (or was due and
    alerts are off). Called every tick (daily_tick). It goes out at the time picked in Settings, never earlier because
    a build happened to run (user, 2026-12-18: picked 11 AM, got it at 9:20 with the 1 PM game's pre-game build); only
    an earlier first puck moves it up, to 90 minutes before. Today's lineup fixes ride in it ("fix")."""
    now = now or et_now()
    rec = read_json(tdir(team) / DAILY_FILE)
    if not isinstance(rec, dict) or not daily_due(rec.get("p"), now, alert_prefs(team)):
        return False
    sent_f = DATA / DAILY_SENT
    sent = read_json(sent_f, {}) or {}
    key = "owner" if team is None else tkey(team)
    today = now.strftime("%Y-%m-%d")
    if sent.get(key) == today:
        return False
    sent[key] = today
    write_atomic(sent_f, json.dumps(sent))
    f = tdir(team) / "daily_send.json"
    lvl = alert_level(team)
    pl = {k: v for k, v in lv_payload(rec["p"], lvl).items() if k not in ("day", "lock", "fix")}
    if lvl == "auto" and isinstance((rec["p"].get("lv") or {}).get("auto"), dict):
        rc = auto_receipt(team, rec["p"]["lv"]["auto"].get("fix"), now)
        if rc:                                    # right under last night, where the lineup line sits for Coach
            ln = pl["body"].split("\n")
            ln.insert(max(len(ln) - 1, 0), rc)         # just above last night
            pl["body"] = "\n".join(ln)
    write_atomic(f, json.dumps(pl))
    notify(f, team)
    fix = rec["p"].get("fix") or []
    if fix:                                       # the lineup fixes rode in the update: no separate "Fix your lineup"
        seen_f = tdir(team) / "alerts_seen.json"
        seen = read_json(seen_f) or {}
        old = seen.get("lineup") or {}
        keys = set(old.get("keys", [])) if old.get("date") == today else set()
        seen["lineup"] = {"date": today, "keys": sorted(keys | set(fix))}
        write_atomic(seen_f, json.dumps(seen))
    if team is None:
        ST["morning_at"] = time.time()            # the pre-game reminder skips a push this recent
    log(f"daily push sent{'' if team is None else ' for team ' + str(team)}: {rec['p'].get('title')}")
    return True


def daily_status(team=None, now=None):
    """Settings > Alerts: did today's daily update go out, and if not, why (user, 2026-12-16: signed up for the 11 AM
    update and it never came). {"state": "sent" | "waiting" | "missed", "why": plain words or None}."""
    now = now or et_now()
    today = now.strftime("%Y-%m-%d")
    key = "owner" if team is None else tkey(team)
    if (read_json(DATA / DAILY_SENT, {}) or {}).get(key) == today:
        return {"state": "sent", "why": None}
    rec = read_json(tdir(team) / DAILY_FILE)
    pl = rec.get("p") if isinstance(rec, dict) else None
    hour = alert_prefs(team)
    if now < daily_at(pl, now, hour) and not (isinstance(pl, dict) and pl.get("day") == today and daily_due(pl, now, hour=hour)):
        return {"state": "waiting", "why": None}
    if not SEND_ALERTS:
        why = "alerts are switched off on the server (SEND_ALERTS)"
    elif not subs_for(team):
        why = "no phone is linked to this team's alerts"
    elif not isinstance(pl, dict) or pl.get("day") != today:
        err = ST["last_error"] if team is None else None
        why = "today's update hasn't been built yet" + (f" (last error: {err})" if err else "")
    elif now.hour >= DAILY_LAST_HOUR and not hour.get("pre"):
        why = "it's past 6 PM, so it was skipped"
    else:
        why = "it's due and will go out within a minute"
    return {"state": "missed", "why": why}


def daily_tick():
    """Every loop tick: send each team's morning push once it is due (11 AM Eastern, or earlier before an early game).
    One team's bad file never stops the others (the owner's goes first), and a missed owner update says why in the log
    once a day."""
    now = et_now()
    teams = [None]
    for f in sorted(TEAMS.glob("*/" + DAILY_FILE)):
        rec = read_json(f, {})
        if isinstance(rec, dict) and rec.get("team") is not None:
            teams.append(rec["team"])
    for t in teams:
        if t is not None or (DATA / DAILY_FILE).exists():
            try:
                daily_send(t, now=now)
            except Exception as e:
                log(f"daily push check failed for {'owner' if t is None else 'team ' + str(t)}: {type(e).__name__}: {e}")
    today = now.strftime("%Y-%m-%d")
    if ST.get("daily_said") != today:
        st = daily_status(None, now)
        if st["state"] == "missed" and "within a minute" not in st["why"]:
            ST["daily_said"] = today
            log(f"daily push NOT sent: {st['why']}")


def extra_alerts_for(work, team=None):
    """Lineup problems, matchup swings in the last two days, next week's plan on the last evening of a matchup, and the
    two playoff-trade pushes (Feb 1, the day before the trade deadline; after 10 AM).
    What was already sent lives in alerts_seen.json so each one goes out once."""
    if not SEND_ALERTS:
        return
    try:
        st = read_json(work / "alerts_state.json")
        if not isinstance(st, dict):
            return
        seen_f = tdir(team) / "alerts_seen.json"
        seen = read_json(seen_f) or {}
        today = et_now().strftime("%Y-%m-%d")
        quiet = not alerts_open(team)                             # before your daily update: only what can't wait
        lvl = alert_level(team)
        lu = st.get("lineup")
        if lu and lu.get("date") == today and not quiet:
            old = seen.get("lineup") or {}
            keys = set(old.get("keys", [])) if old.get("date") == today else set()
            new = [i for i in lu["items"] if i["key"] not in keys]
            if new and lvl == "scout":                            # the fact, no pick (build.lineup_fact)
                dl = str(lu.get("deadline") or "").replace(":00", "")
                alert("Lineup check", ". ".join(i.get("fact") or i["text"].rstrip(".") for i in new[:2]) + "."
                      + (f" Lineups lock at {dl}." if dl else ""), "fh-lineup", team)
            elif new and lvl != "auto":                           # Autopilot makes these itself and sends a receipt
                dl = str(lu.get("deadline") or "").replace(":00", "")
                alert("Fix your lineup" + (f" by {dl}" if dl else ""),       # short, like the daily update (2026-12-18)
                      ". ".join(i.get("short") or i["text"].rstrip(".") for i in new[:2]) + ".", "fh-lineup", team)
            seen["lineup"] = {"date": today, "keys": sorted(keys | {i["key"] for i in lu["items"]})}
        sw = st.get("swing")
        if sw:
            b = seen.get("swing") or {}
            if b.get("date") != today:
                b = {"date": today, "p": sw["p"], "n": 0}               # the day's starting point; no alert yet
            elif abs(sw["p"] - b["p"]) >= SWING and b["n"] < SWING_MAX_PER_DAY:
                up = sw["p"] > b["p"]
                lead = "lead" if sw["me"] > sw["opp"] else ("trail" if sw["me"] < sw["opp"] else "are tied with")
                alert(f"Win chance {'up' if up else 'down'} to {sw['p'] * 100:.0f}%",
                      f"It was {b['p'] * 100:.0f}%. You {lead} {sw['opp_name']} "
                      + (f"{sw['me']:.1f} to {sw['opp']:.1f}" if lead != "are tied with" else f"at {sw['me']:.1f}")
                      + f" with {sw['days_left']} day{'s' if sw['days_left'] != 1 else ''} left.", "fh-swing", team)
                b = {"date": today, "p": sw["p"], "n": b["n"] + 1}
            seen["swing"] = b
        la = st.get("lookahead")
        if la and et_now().hour >= 17 and seen.get("lookahead") != la["mp"]:
            la = lv_payload(la, lvl)
            alert(la["title"], la["body"], "fh-lookahead", team)
            seen["lookahead"] = la["mp"]
        promo_alert(st.get("promo"), seen, team, quiet)
        po = st.get("playoffs")                                   # playoff trades: Feb 1 and the deadline's eve
        if po and not quiet and et_now().hour >= 10 and po["key"] not in (seen.get("playoffs") or []):
            po = dict(po, **{k: v for k, v in lv_payload(po, lvl).items() if k in ("title", "body")})
            alert(po["title"], po["body"], "fh-playoffs", team)
            seen["playoffs"] = (seen.get("playoffs") or []) + [po["key"]]
        write_atomic(seen_f, json.dumps(seen))
    except Exception as e:                                        # an extra: never fail a build over it
        log(f"extra alerts skipped: {type(e).__name__}: {e}")


def selfcheck_now():
    """Daily self-check (roadmap #6): compare the published data with a fresh read-only read of ESPN. Differences go to
    selfcheck.json (owner page /admin/selfcheck); an important one sends one push a day. Never fails anything."""
    try:
        import selfcheck as SC
        import analyze as A
        if not os.environ.get("ESPN_S2") and os.environ.get("ESPN_2"):
            os.environ["ESPN_S2"] = os.environ["ESPN_2"]
        live = live_dir()
        site = read_json(live / "data.json") if live else None
        if not isinstance(site, dict):
            log("self-check skipped: no published data")
            return None
        res = SC.run(site, A.get_config())
        f = DATA / "selfcheck.json"
        runs, txt = SC.record(read_json(f) or [], res, et_now().strftime("%Y-%m-%d"))
        res.pop("pushed", None)                                   # never pushed to the phone (user, 2026-12-06)
        write_atomic(f, json.dumps(runs))
        log(f"self-check: {len(res['diffs'])} difference(s); not checked: {', '.join(res['skipped']) or 'none'}")
        if txt:
            log(f"self-check (owner page only, never pushed): {txt}")   # user 2026-12-06: the daily push was annoying
        return res
    except (Exception, SystemExit) as e:                        # an extra: never break the server over it
        log(f"self-check skipped: {type(e).__name__}: {e}")
        return None


def accuracy_now(site_dir):
    """Projection tracker (accuracy.py): save today's projections before puck drop and score earlier days. Owner pages
    /admin/accuracy and /admin/accuracy.csv only. Never fails anything."""
    try:
        import accuracy as AC
        site = read_json(Path(site_dir) / "data.json")
        if not isinstance(site, dict):
            return None
        gl = read_json(Path(site_dir) / "gamelog.json")
        res = AC.update(DATA / "accuracy", site, gl if isinstance(gl, dict) else {}, int(time.time() * 1000))
        if res.get("logged") or res.get("scored"):
            log(f"projection tracker: logged {res.get('logged') or '-'}, scored {res.get('scored')} day(s)")
        return res
    except Exception as e:                                       # an extra: never break the server over it
        log(f"projection tracker skipped: {type(e).__name__}: {e}")
        return None


def do_build(reason, keep):
    work = DATA / "work"
    shutil.rmtree(work, ignore_errors=True)
    work.mkdir(parents=True)
    env = build_env()
    env["FH_KEEP"] = keep or ""
    env["FH_LEAGUE_KIND"] = league_kind()
    env["FH_RECORD"] = str(work / "snapshot.json.gz")
    t0 = time.time()
    log(f"build start: {reason}")
    with open(work / "build.log", "w", encoding="utf-8") as f:
        code = run_build(env, work, f)
    tail = (work / "build.log").read_text(encoding="utf-8", errors="replace")[-1500:]
    shutil.copyfile(work / "build.log", DATA / "last_build.log")
    site = work / "site"
    if code != 0 or not (site / "index.html").exists():
        ST["last_error"] = f"{reason}: build failed (" + (f"timed out after {BUILD_TIMEOUT // 60} min"
                                                          if "build stopped: still running" in tail else f"exit {code}") + ")"
        log(f"build FAILED ({code}) after {time.time() - t0:.0f}s\n{tail}")
        login_failed(tail)
        build_failed(reason, code, tail)
        return False
    ST["login"] = False
    ST["fail_streak"] = 0
    ok, why, held = gate(site)
    if not ok:
        ST["last_error"] = f"{reason}: held back ({why})"
        log(f"HELD BACK: {why}")
        if held and time.time() - ST["held_alert_at"] > 6 * 3600:     # say it once, not at every retry
            ST["held_alert_at"] = time.time()
            f2 = DATA / "held_alert.json"
            write_atomic(f2, json.dumps(held))
            notify(f2)
        return True
    payload = work / "notify_payload.json"
    keep_payload = DATA / "notify_payload.json"
    if payload.exists():
        shutil.copyfile(payload, keep_payload)
    reminder = work / "reminder_payload.json"
    keep_reminder = DATA / "reminder_payload.json"
    if reminder.exists():
        shutil.copyfile(reminder, keep_reminder)
    elif keep_reminder.exists():
        keep_reminder.unlink()                    # nothing left to do today
    if (work / "snapshot.json.gz").exists():
        tmp = DATA / "last_snapshot.json.gz.tmp"   # whole or nothing: a team build may be reading the old one
        shutil.copyfile(work / "snapshot.json.gz", tmp)
        os.replace(tmp, DATA / "last_snapshot.json.gz")
    accuracy_now(site)                            # before publish(), which moves the folder
    publish(site)
    MON.heartbeat()                               # Better Stack heartbeat: builds are going through
    injury_alerts_for(work)
    extra_alerts_for(work)
    ST["last_error"] = None
    log(f"build published in {time.time() - t0:.0f}s: {reason} ({why})")
    try:                                          # the app code changed while this build ran: put the newest code on top
        shell_update("caught up after a build")
    except Exception as e:
        log(f"shell update after build failed: {e}")
    if reason.startswith("morning"):
        threading.Thread(target=selfcheck_now, daemon=True).start()
    daily_keep(work)                              # the daily update waits for its hour (daily_tick), freshest text wins
    if reason.startswith("pre-game") and keep_reminder.exists():
        move_reminder(keep_reminder)
    autopilot_now(reason)
    pickups_now(reason)
    queue_teams(reason)                           # friends' teams build in their own line (team_loop), after this
    return True


def move_reminder(path, team=None, now=None):
    """The pre-game reminder: once a day, a few hours before puck drop, only for moves still not made (made moves drop
    off the plan). Never before the daily update (user, 2026-12-18: everything came at 9:20 though he picked 11 AM):
    the update is still to come before puck drop and names the same moves, so the reminder stands down for the day.
    Skipped too when the update went out in the last 90 minutes (it would say the same thing). True when sent."""
    now = now or et_now()
    day = now.date()
    done = ST["team_reminded"] if team is not None else None
    if (done.get(team) if done is not None else ST["reminded_day"]) == day:
        return False
    mark = (lambda: done.__setitem__(team, day)) if done is not None else (lambda: ST.__setitem__("reminded_day", day))
    if alert_level(team) == "scout":              # Scout makes every call: no "Add Fiala" nudge (help levels, 2026-12-18)
        mark()
        return False
    if not alerts_open(team, now):
        mark()                                    # the daily update will carry these moves
        return False
    if team is None and daily_went(None, now) and time.time() - ST["morning_at"] <= 90 * 60:
        return False
    mark()
    notify(path, team)
    log("move reminder sent" + ("" if team is None else f" for team {team}"))
    return True


def run_build(env, work, f):
    """Run build.py, its output into the open log f. Exit code; -9 when it ran past BUILD_TIMEOUT, with a last log line
    that says so (a -9 without it is the machine killing it, e.g. out of memory)."""
    try:
        with RUNNER:
            return subprocess.run(BUILD_CMD, cwd=work, env=env, stdout=f, stderr=subprocess.STDOUT,
                                  timeout=BUILD_TIMEOUT).returncode
    except subprocess.TimeoutExpired:
        f.flush()
        f.write(f"\nbuild stopped: still running after {BUILD_TIMEOUT // 60} min (BUILD_TIMEOUT)\n")
        f.flush()
        return -9


def build_env():
    env = dict(os.environ)
    if not env.get("ESPN_S2") and env.get("ESPN_2"):
        env["ESPN_S2"] = env["ESPN_2"]
    if HOT["web"]:
        env["FH_WEB_DIR"] = str(HOT["web"])
    return env


def friend_teams(reason):
    """Friends' teams to build after this owner build: ones asked for first, then every team someone used in the last
    FRIEND_IDLE_DAYS days (every team with an account at the morning build, so nobody wakes up to old news)."""
    try:
        seen = AU.teams()
    except Exception as e:
        log(f"friends' teams unreadable: {e}")
        return []
    with LOCK:
        want = set(ST["team_want"])
    cutoff = time.time() - FRIEND_IDLE_DAYS * 86400
    every = reason.startswith("morning")
    ts = [t for t in sorted(seen) if t != OWNER_TEAM
          and (t in want or every or seen[t] >= cutoff or live_dir(t) is None)]
    return (sorted(t for t in ts if t in want) + [t for t in ts if t not in want])[:FRIEND_MAX]


def queue_teams(reason):
    """After an owner build goes live: put friends' teams (built on its ESPN answers) and teams in other leagues (their
    own logins) in the team line. Asked-for teams first. The owner's own builds never wait behind this line."""
    for t in friend_teams(reason):
        queue_team(t, reason=reason)
    for key, _, _ in other_teams(reason):
        queue_team(key, reason=reason)


def queue_team(key, reason="", front=False, fresh=False):
    """Add a team to the team line. front: someone asked for it (Refresh, Keep, a change in ESPN) and it goes next;
    a team already building gets one more turn after it, since that build may have read ESPN before the change.
    fresh: read ESPN directly instead of the owner build's answers. Returns 'started', 'queued' or 'building'."""
    with LOCK:
        old = ST["team_reason"].get(key)
        ST["team_reason"][key] = _merge((old, "") if old else None, (reason, ""))[0] if reason else (old or "")
        if fresh:
            ST["team_fresh"].add(key)
        q = ST["team_q"]
        if key in q:
            if front:
                q.remove(key)
                q.insert(0, key)
            state = "queued"
        elif key == ST["team_building"] and not front:
            state = "building"
        else:
            idle = ST["team_building"] is None and not q and not ST["building"]
            q.insert(0, key) if front else q.append(key)
            state = "started" if idle else "queued"
    TEAM_EV.set()
    return state


def team_busy(team):
    """Is this team's page about to change (building, in the line, or waiting on an owner build that will queue it)?"""
    with LOCK:
        if team is None:
            return bool(ST["building"])
        return team == ST["team_building"] or team in ST["team_q"] or bool(ST["building"] and team in ST["team_want"])


def team_next():
    """The next team to build, or None. The owner's build always goes first."""
    with LOCK:
        if ST["building"] or not ST["team_q"]:
            return None
        key = ST["team_q"].pop(0)
        fresh = key in ST["team_fresh"]
        ST["team_fresh"].discard(key)
        ST["team_building"] = key
        ST["team_started"][key] = time.time()
        return key, fresh, ST["team_reason"].pop(key, "") or "team"


def build_team(key, fresh, reason):
    """Build one team from the line. A friend in the operator's league reuses the owner build's ESPN answers unless
    fresh; a team in another league is read with its own person's login."""
    if not isinstance(key, str):
        snap = DATA / "last_snapshot.json.gz"
        return do_team_build(key, reason, None if fresh else snap)
    try:
        found = {okey(ref): (ref, who) for ref, _, who in AU.refs_in_use(HOME["league"]).values()}
    except Exception as e:
        log(f"other leagues' teams unreadable: {e}")
        return False
    if key not in found:
        log(f"team {key} not built: nobody looks at it any more")
        return False
    ref, who = found[key]
    login, why = team_login(ref, who)
    if not login:
        log(f"team {key} not built: {why}")
        with LOCK:
            ST["team_want"].discard(key)
            ST["team_why"][key] = why
        return False
    return do_team_build(key, reason, None, ref=ref, login=login)


def team_loop():
    """The team line: one team at a time, never while an owner build runs or waits. A team that fails is logged and
    the line goes on."""
    while True:
        TEAM_EV.wait(30)
        TEAM_EV.clear()
        while True:
            job = team_next()
            if not job:
                break
            try:
                build_team(*job)
            except Exception as e:
                log(f"team {job[0]} build crashed: {type(e).__name__}: {e}")
            finally:
                with LOCK:
                    ST["team_building"] = None


def other_teams(reason):
    """Teams outside the operator's league to build: [(folder, ref, account)], the same rules as friend_teams."""
    try:
        use = AU.refs_in_use(HOME["league"])
    except Exception as e:
        log(f"other leagues' teams unreadable: {e}")
        return []
    with LOCK:
        want = set(ST["team_want"])
    cutoff = time.time() - FRIEND_IDLE_DAYS * 86400
    every = reason.startswith("morning")
    out = [(okey(ref), ref, who) for ref, seen, who in use.values()
           if okey(ref) in want or every or seen >= cutoff or live_dir(okey(ref)) is None]
    return sorted(out, key=lambda x: x[0] not in want)[:FRIEND_MAX]


def team_login(ref, who):
    """The build settings that let a team outside the operator's league be read with its own person's login, or
    (None, why). ESPN: the cookies saved by Connect ESPN (espn_link). Other platforms: their own link module."""
    pf = (ref.get("platform") or "espn").lower()
    try:
        if pf == "espn":
            import espn_link
            c = espn_link.cookies_for(who)
            if not c and ref.get("public"):              # a public league: read with no login at all
                return {"ESPN_S2": "", "SWID": "", "ESPN_PUBLIC": "1"}, ""
            if not c:
                return None, "no ESPN login saved (Connect ESPN)"
            return {"ESPN_S2": c.get("espn_s2") or c.get("ESPN_S2") or "", "SWID": c.get("SWID") or c.get("swid") or ""}, ""
        mod = __import__(f"{pf}_link")
        return mod.build_env_for(who)
    except ImportError:
        return None, f"{pf} accounts can't be linked yet"
    except Exception as e:
        return None, f"{type(e).__name__}: {e}"


def do_team_build(team, reason, snapshot, ref=None, login=None):
    base = tdir(team)
    work, state = base / "work", base / "state"
    shutil.rmtree(work, ignore_errors=True)
    work.mkdir(parents=True)
    (state / "history").mkdir(parents=True, exist_ok=True)
    env = build_env()
    env.pop("FH_RECORD", None)
    with LOCK:
        keep = ST["team_keep"].pop(team, "")
        ST["team_want"].discard(team)
    env.update(TEAM_ID=str(team), FH_STATE_DIR=str(state), FH_FRIEND="1", FH_KEEP=keep or "",
               FH_LEAGUE_KIND=league_kind(team))
    if ref is not None:                       # another league: its own league, season and login; nothing shared
        env.update(TEAM_ID=str(ref["team"]), LEAGUE_ID=str(ref["league"]), PLATFORM=str(ref.get("platform") or "espn"),
                   SEASON=str(ref.get("season") or HOME["season"]), **(login or {}))
        for k in ("FH_RECORD", "FH_SHARE", "FH_REPLAY"):
            env.pop(k, None)
        with LOCK:
            ST["team_why"].pop(team, None)
    elif snapshot and Path(snapshot).exists():
        env["FH_SHARE"] = str(snapshot)
    t0 = time.time()
    with open(work / "build.log", "w", encoding="utf-8") as f:
        code = run_build(env, work, f)
    site = work / "site"
    if code != 0 or not (site / "index.html").exists():
        tail = (work / "build.log").read_text(encoding="utf-8", errors="replace")[-600:]
        log(f"team {team} build FAILED ({code}) after {time.time() - t0:.0f}s\n{tail}")
        MON.message(f"Friend's team build failed (exit {code})", key=f"team-build:{team}:{code}",
                    team=str(team), reason=reason, log_tail=tail)
        first_build_failed(team, f"build exit {code}")
        return False
    ok, why, _ = gate(site, team)
    if not ok:
        log(f"team {team} HELD BACK: {why}")
        first_build_failed(team, f"held back: {why}")
        return True
    publish(site, team)
    injury_alerts_for(work, team)
    extra_alerts_for(work, team)
    daily_keep(work, team)
    if reason.startswith("pre-game") and (work / "reminder_payload.json").exists():
        move_reminder(work / "reminder_payload.json", team)
    log(f"team {team} published in {time.time() - t0:.0f}s ({why})")
    autopilot_now(reason, team)
    pickups_now(reason, team)
    return True


FEEDBACK = "feedback.json"


def feedback_add(me, text, where=""):
    """Settings > Send feedback: kept (newest 200) for the owner's Settings > Friends, and pushed to the owner's phone
    right away (2026-12-19: testers need an easy way to tell Jack what's rough)."""
    team = None
    try:
        team = next((t["name"] for t in my_teams(me) if t.get("active")), None)
    except Exception:
        pass
    row = {"at": int(time.time()), "user": me["name"], "first": me.get("first") or "", "team": team, "text": text,
           "where": where}
    with LOCK:
        rows = read_json(DATA / FEEDBACK, []) or []
        rows = (rows + [row])[-200:]
        write_atomic(DATA / FEEDBACK, json.dumps(rows, indent=1))
    log(f"feedback from {me['name']}: {len(text)} chars")
    if not AUTHM.is_operator(me):
        alert(f"Feedback from {me.get('first') or me['name']}", text[:170] + ("…" if len(text) > 170 else ""),
              "fh-feedback-" + str(row["at"]))
    return {"ok": True}


FIRST_FAIL_WHY = "I couldn’t finish reading your league this time. I’ve flagged it and I’ll keep trying"


def first_build_failed(team, what):
    """A new team in another league whose very first build failed or was held back: without this, "Building your plan"
    would spin forever (2026-12-19, first outside tester). The person sees the "can't read this team yet" page with a
    plain reason instead (their next visit tries again), and the owner's phone gets one heads-up a day per team."""
    if not isinstance(team, str) or live_dir(team) is not None:
        return
    with LOCK:
        ST["team_why"][team] = FIRST_FAIL_WHY
        said = ST.setdefault("first_fail_day", {})
        day = str(et_now().date())
        if said.get(team) == day:
            return
        said[team] = day
    who = ""
    try:
        for name, u in AU.users().items():
            if any(okey(t) == team for t in AUTHM.teams_of(u)):
                who = u.get("first") or name
                break
    except Exception:
        pass
    log(f"team {team} first build didn't go live ({what})")
    alert("A new team didn’t build", f"{who or 'A new account'}’s first plan didn’t build ({what}). See Ryft Control.",
          "fh-first-fail")


def _build_thread(reason, keep):
    ok = False
    try:
        ok = do_build(reason, keep)
    except Exception as e:
        ST["last_error"] = f"{reason}: {type(e).__name__}: {e}"
        log(f"build crashed: {type(e).__name__}: {e}")
    with LOCK:
        try:
            runs = load_runs()
            runs.append({"reason": reason, "ok": ok, "at": int(time.time())})
            save_runs(runs)
        except Exception as e:                    # a full volume: never leave the slot taken, or no build runs again
            log(f"build record not saved: {type(e).__name__}: {e}")
        finally:
            ST["building"] = None
            nxt, ST["queued"] = ST["queued"], None
    if nxt:
        request_build(nxt[0], nxt[1], settle=False)          # a queued post-game build has already waited
    TEAM_EV.set()                                            # the team line goes on once no owner build is waiting


SCHEDULED = ("morning", "pre-game", "post-game", "lock")


def _merge(old, new):
    """One waiting slot, but nothing important is lost: the newest Keep list always survives, and a scheduled build's
    name (which decides the morning alert and tells the scheduler it ran) beats an on-open or background one."""
    if not old:
        return new
    reason = old[0] if old[0].startswith(SCHEDULED) and not new[0].startswith(SCHEDULED) else new[0]
    return (reason, new[1] or old[1])


def request_build(reason, keep="", settle=True):
    """Start a build, or queue it if one is running. Returns 'started', 'queued' or 'waiting'.
    Post-game builds wait SETTLE_S for final stats without holding the build slot, so Keep taps and refreshes in the
    meantime still run right away."""
    if settle and SETTLE_S and reason.startswith("post-game"):
        with LOCK:
            if reason in ST["pending"]:
                return "waiting"
            ST["pending"][reason] = time.time()
        threading.Timer(SETTLE_S, _settled, args=(reason,)).start()
        return "waiting"
    with LOCK:
        if ST["building"]:
            ST["queued"] = _merge(ST["queued"], (reason, keep or ""))
            return "queued"
        ST["building"] = reason
        ST["last_start"] = time.time()
    threading.Thread(target=_build_thread, args=(reason, keep or ""), daemon=True).start()
    return "started"


def _settled(reason):
    with LOCK:
        ST["pending"].pop(reason, None)
    log(f"stats settled: {reason} -> {request_build(reason, settle=False)}")


def request_refresh(reason, keep, force, team=None):
    """The app asked for fresh data (on open, the Refresh button, the Keep button). A friend's team is rebuilt right
    after the owner's next build (a Keep tap or a forced refresh starts one)."""
    if team is not None:
        with LOCK:
            ST["team_want"].add(team)
            if keep is not None:
                ST["team_keep"][team] = keep
            since = time.time() - ST["team_started"].get(team, 0)
            waiting = team in ST["team_q"]
        team_age = data_age_min(team)
        label = f"{reason or 'on-open'} {datetime.now():%Y-%m-%d %H:%M}"
        if keep is not None or force:
            # Only this team, read straight from ESPN (it may show a change just made). Before 2026-12-16 every
            # friend's Refresh rebuilt the owner's team and then every active friend's.
            if keep is None and not waiting and team != ST["team_building"] and since < TEAM_AGAIN_S:
                return {"state": "recent", "age_min": team_age}
            return {"state": queue_team(team, label, front=True, fresh=True), "age_min": team_age}
        if team_busy(team):
            return {"state": "building", "age_min": team_age}
        if team_age is not None and team_age < STALE_MIN:
            return {"state": "fresh", "age_min": team_age}
        own = data_age_min()
        if own is not None and own < STALE_MIN and (DATA / "last_snapshot.json.gz").exists():
            return {"state": queue_team(team, label), "age_min": team_age}    # the owner's answers are fresh enough
    age = data_age_min(team)
    label = f"{reason or 'on-open'} {datetime.now():%Y-%m-%d %H:%M}"
    if keep is not None:                                        # a Keep tap must never be dropped: queue it if needed
        return {"state": request_build(label, keep, settle=False), "age_min": age}
    with LOCK:
        building = ST["building"]
        since = (time.time() - ST["last_start"]) / 60
    if building:
        # The running build may have read ESPN before a change you just made (user 2026-12-09: two adds made a second
        # apart, the update showed only the first). A refresh you asked for queues one more build after it.
        if force and since > 0.1:
            request_build(label, settle=False)
        return {"state": "building", "age_min": age}
    wanted = force or age is None or age >= STALE_MIN
    if not wanted:
        return {"state": "fresh", "age_min": age}
    if since < (0.33 if force else STALE_MIN / 3) or (ST["login"] and not force and since < 60):
        return {"state": "recent", "age_min": age}              # one was just tried: do not hammer ESPN
    request_build(label)
    return {"state": "started", "age_min": age}


def status(team=None):
    b = team_busy(team)
    age = data_age_min(team)
    return {"ok": True, "building": bool(b), "age_min": None if age is None else round(age, 1),
            "has_site": live_dir(team) is not None, "last_error": ST["last_error"], "login_expired": ST["login"]}


# ---------------------------------------------------------------- scheduler.py, run locally
def sched_titles():
    with LOCK:
        t = [f"Daily ({r['reason']})" for r in load_runs() if r.get("ok")]
        if ST["building"]:
            t.append(f"Daily ({ST['building']})")
        if ST["queued"]:
            t.append(f"Daily ({ST['queued'][0]})")
        t += [f"Daily ({r})" for r in ST["pending"]]
    return t


def sched_start(reason):
    log(f"scheduler: {reason} -> {request_build(reason)}")


def stale_alert():
    age = data_age_min()
    now = et_now()                                # Eastern time: the server's own clock is UTC
    if age is None or age < STALE_ALERT_H * 60 or not (9 <= now.hour <= 21) or ST["alerted_day"] == now.date():
        return
    ST["alerted_day"] = now.date()
    if ST["login"]:
        return                                    # the sign-in alert already said why
    alert("Ryft is not updating",
          f"The app has not updated in {age / 60:.0f} hours. The latest error: {ST['last_error'] or 'none recorded'}. "
          "Check the Railway logs.")


FRESH_MIN = float(os.environ.get("FRESH_MIN") or 20)


def keep_fresh():
    """Waking hours: rebuild in the background when the data is older than FRESH_MIN, so opening the app is instant."""
    hr = et_now().hour
    if hr < 7 and hr >= 1:                        # sleep 1am-7am ET
        return
    age = data_age_min()
    with LOCK:
        if ST["building"] or ST["queued"]:
            return
        since = (time.time() - ST["last_start"]) / 60
    if ST["login"] and since < 60:                # ESPN said no: try once an hour, not every few minutes
        return
    if (age is None or age >= FRESH_MIN) and since >= FRESH_MIN / 2:
        log(f"keep-fresh: data is {age if age is None else round(age)} min old -> {request_build('auto-fresh')}")


INJ = {"last": 0.0, "seen": {}}                 # injury watch: last ESPN read, {difference: when it started a build}


def injury_watch(get=None, now=None):
    """Waking hours, every injwatch.WATCH_S: read the league's rosters from ESPN and start a build the moment any
    rostered player's injury status differs from the live page (user, 2026-12-15, Robert Thomas OUT on ESPN while the
    app still had him healthy), or any team's roster does: adds, drops, IR and lineup moves by every manager in the
    league (injwatch.roster_changes; user, 2026-12-19, his brother's Kaprizov off IR still showing on IR). Covers your team and every friend's team in your league. Returns what it found."""
    import injwatch as IW
    now = time.time() if now is None else now
    hr = et_now().hour
    if HOME["platform"] != "espn" or IW.QUIET_HOURS[0] <= hr < IW.QUIET_HOURS[1] or now - INJ["last"] < IW.WATCH_S:
        return None
    INJ["last"] = now
    if ST["login"]:
        return None                               # the sign-in is broken: the build path already says so
    try:
        import analyze as A
        cfg = A.get_config()
        js = IW.read_league(cfg, get or A.espn_get)
    except SystemExit:
        return None
    except Exception as e:
        log(f"injury watch: ESPN read failed: {type(e).__name__}: {e}")
        return None
    rosters = IW.espn_statuses(js)
    slots = IW.espn_slots(js, A.slot_name)
    found, teams, moved, mteams = [], [], [], []
    for team in [None] + friend_live_teams():
        live = live_dir(team)
        site = read_json(live / "data.json") if live else None
        if not site:
            continue
        diff = IW.changes(rosters.get(OWNER_TEAM if team is None else team), site.get("mine"))
        if diff:
            found += diff
            teams.append(team)
        mv = IW.roster_changes(slots, site.get("teams"))
        if mv:
            moved += [m for m in mv if m not in moved]
            mteams.append(team)
    INJ["seen"] = {k: t for k, t in INJ["seen"].items() if now - t < IW.SAME_CHANGE_MIN * 60}
    if moved:                                     # any manager's add, drop or lineup/IR move (user, 2026-12-19)
        sig = "roster " + IW.signature(moved)
        tries = INJ.setdefault("tries", {})
        for k in [k for k, ts in tries.items() if not any(now - t < 6 * 3600 for t in ts)]:
            tries.pop(k)
        if sig not in INJ["seen"] and len(tries.get(sig, [])) < 2:   # a difference a build can't clear stops after 2
            INJ["seen"][sig] = now
            tries.setdefault(sig, []).append(now)
            with LOCK:
                ST["team_want"].update(t for t in mteams if t is not None)
            what = "; ".join(f"{t}: {n} {w}" for t, n, w in moved[:4]) + (f" (+{len(moved) - 4} more)" if len(moved) > 4 else "")
            log(f"roster watch: {what} -> "
                f"{request_build('roster moves ' + datetime.now().strftime('%Y-%m-%d %H:%M'), settle=False)}")
    if not found:
        return []
    sig = IW.signature(found)
    if sig in INJ["seen"]:
        return found                              # already building (or built) for this exact news
    INJ["seen"][sig] = now
    with LOCK:
        ST["team_want"].update(t for t in teams if t is not None)
    what = "; ".join(f"{n} {a.lower()} -> {b.lower()}" for n, a, b in found[:4])
    log(f"injury watch: {what} -> {request_build('injury news ' + datetime.now().strftime('%Y-%m-%d %H:%M'), settle=False)}")
    return found


APP_ONLY = {"server.py", "site_builder.py", "pwa.py", "notify.py", "scheduler.py", "watch.py", "injwatch.py"}


def model_changed():
    """True when the deployed model/data code differs from what made the live data (needs a full ESPN build).
    App-look changes (web/, site_builder.py, pwa.py) only need the quick shell update."""
    import hashlib
    h = hashlib.sha1()
    for p in sorted([p for p in CODE.glob("*.py") if p.name not in APP_ONLY] + list((CODE / "tools").glob("*.py"))
                    + list((CODE / "platforms").glob("*.py"))):
        h.update(p.name.encode())
        h.update(p.read_bytes())
    stamp, f = h.hexdigest(), DATA / "model_stamp.txt"
    try:
        same = f.read_text().strip() == stamp
    except Exception:
        same = False
    write_atomic(f, stamp)
    return not same


HOT = {"web": None, "sha": None}          # web/ files pulled straight from GitHub, ahead of Railway's redeploy


def web_dir():
    return HOT["web"] or CODE / "web"


def shell_update(why):
    """Put new app code live next to the current data, for the owner's team and every friend's: no ESPN build, a second
    or two. The open app reloads itself. True when the owner's page changed."""
    done = _shell_one(why, None)
    for t in friend_live_teams() + other_live_teams():
        try:
            _shell_one(why, t)
        except Exception as e:
            log(f"team {t} shell update failed: {e}")
    return done


def _shell_one(why, team):
    import site_builder
    import pwa
    with PUB:                                     # a full build cannot go live halfway through this
        for _ in range(2):
            src = live_dir(team)
            if not src:
                return False
            site_builder.WEB = web_dir()
            work = tdir(team) / "shellwork"
            shutil.rmtree(work, ignore_errors=True)
            shutil.copytree(src, work)
            before = (read_json(work / "version.json", {}) or {}).get("code")
            site_builder.write_shell(work)
            pwa.write_files(str(work))
            after = site_builder.write_version(work)["code"]
            if after == before:
                shutil.rmtree(work, ignore_errors=True)
                return False
            if live_dir(team) != src:              # cannot happen while PUB is held; kept as a guard
                continue
            _publish(work, team)
            log(f"app code {before} -> {after} live in seconds ({why})" + (f", team {team}" if team else ""))
            return True
    return False


REPO = os.environ.get("GH_REPO", "jbaur0219/fantasy-hockey")
HOT_EVERY = int(os.environ.get("HOT_EVERY") or 15)


def _get(url):
    from urllib.request import Request, urlopen
    return urlopen(Request(url, headers={"User-Agent": "fantasy-hockey-server"}), timeout=20).read()


def hot_ok(files):
    """A quick sanity check before new app code goes live for everyone: complete files, page slots in place.
    (A cut-off download or a broken page.html would otherwise blank the app until the next push.)"""
    page, css, js = (files.get(f, b"") for f in ("page.html", "app.css", "app.js"))
    if any(k not in page for k in (b"__CSS__", b"__JS__", b"__DATA__")):
        return "page.html is missing a slot"
    if len(js) < 10000 or len(css) < 2000:
        return "app.js or app.css looks cut off"
    if not js.rstrip().endswith((b"}", b")", b";")):
        return "app.js does not end cleanly"
    return None


def hot_apply(sha, files):
    """Put GitHub's web/ files live. Anything wrong: keep the code that is live now (and the builds keep using it)."""
    cur = web_dir()
    if not any((cur / f).read_bytes() != b for f, b in files.items()):
        return False
    bad = hot_ok(files)
    if bad:
        log(f"hot update {sha[:7]} skipped: {bad}")
        return False
    d = DATA / "hotweb" / sha[:12]
    d.mkdir(parents=True, exist_ok=True)
    for f, b in files.items():
        (d / f).write_bytes(b)
    prev = dict(HOT)
    HOT["web"], HOT["sha"] = d, sha
    try:
        shell_update(f"GitHub {sha[:7]}")
    except Exception as e:
        HOT.update(prev)                          # the builds go on with the last code that worked
        log(f"hot update {sha[:7]} failed, kept the live code: {type(e).__name__}: {e}")
        return False
    # keep the two before it: a build that started a moment ago may still be reading one of them
    olds = sorted((p for p in (DATA / "hotweb").iterdir() if p != d and p != prev.get("web")), key=lambda p: p.stat().st_mtime)
    for old in olds[:-2]:
        shutil.rmtree(old, ignore_errors=True)
    return True


def hot_loop():
    """Every few seconds: has main moved on GitHub? If its web/ files differ, put them live right away."""
    import re
    last = None
    time.sleep(20)
    while True:
        try:
            refs = _get(f"https://github.com/{REPO}.git/info/refs?service=git-upload-pack")
            m = re.search(rb"([0-9a-f]{40}) refs/heads/main", refs)
            sha = m.group(1).decode() if m else None
            if sha and sha != last:
                files = {f: _get(f"https://raw.githubusercontent.com/{REPO}/{sha}/web/{f}")
                         for f in ("page.html", "app.css", "app.js")}
                hot_apply(sha, files)
                last = sha
        except Exception as e:
            log(f"hot update check failed: {type(e).__name__}: {e}")
        time.sleep(HOT_EVERY)


BACKUP_HOUR = int(os.environ.get("BACKUP_HOUR") or 4)   # ET; overnight, between the last and first builds


def backup_tick():
    """Once a night (about 4 AM ET, never mid-build): pack, encrypt and upload the volume (backup.py). Two failed
    nights in a row send one alert a day. Never breaks the server."""
    import backup as BK
    now = et_now()
    today = now.date()
    if not (BACKUP_HOUR <= now.hour < BACKUP_HOUR + 3) or ST["building"] or BK.done_today(DATA, today):
        return None
    if not BK.config():
        BK.run(DATA, today)                                     # records "not set up" once a day, no network
        return None
    res = BK.run(DATA, today)
    if res.get("ok"):
        log(f"backup: {'unchanged, skipped' if res.get('skipped') else 'uploaded'} {res.get('name')} "
            f"({int(res.get('bytes') or 0) / 1024:.0f} KB); removed {len(res.get('deleted') or [])} old")
    else:
        log(f"backup FAILED ({res.get('fails')} night(s) in a row): {res.get('error')}")
        if res.get("fails", 0) >= 2:
            alert("Backups failing",
                  f"The nightly backup failed {res['fails']} nights in a row. See /admin/backups.", "fh-backup")
    return res


import liveact  # noqa: E402


def live_team(user, saved):
    """The team an account's Live Activity shows: the one it looks at now (Settings > Your teams), never the team its
    phone's token arrived with. An open sign-up with no team yet, or a removed account, gets nothing, never the owner's
    matchup (2026-12-19, first outside tester)."""
    if not user:
        return None if not AUTH_ON else saved          # the owner's phone before sign-in existed
    me = AU.view(user)
    if not me or me.get("no_team"):
        return liveact.NO_TEAM
    return Handler.team(me)


LIVEACT = liveact.Live(DATA, lambda team: _live_data(team), lambda *a: _live_send(*a), lambda u: _live_get(u),
                       log=lambda m: log(m), team_for=lambda user, saved: live_team(user, saved))

WORKERS = {}                                  # name -> (thread, target): watched by watchdog()


def start_worker(name, target):
    t = threading.Thread(target=target, daemon=True, name=name)
    WORKERS[name] = (t, target)
    t.start()
    return t


def watchdog(now=None):
    """Once a minute: a background worker that died (an error that escaped it) is started again, and an update loop
    that stopped ticking is reported (Sentry, and /health answers 503 so an uptime check alerts). Before this, a dead
    loop meant no builds and no "not updating" alert either, because that alert lives in the same loop."""
    now = time.time() if now is None else now
    for name, (t, target) in list(WORKERS.items()):
        if not t.is_alive():
            log(f"watchdog: {name} had stopped, starting it again")
            MON.message(f"Server worker stopped: {name}", key=f"worker:{name}")
            if name == "loop":
                ST["tick_at"] = now
            start_worker(name, target)
    stalled = loop_stalled(now)
    if stalled and not ST["stall_said"]:
        log(f"watchdog: the update loop hasn't ticked in {(now - ST['tick_at']) / 60:.0f} min")
        MON.message("Update loop stalled", key="loop-stalled")
    ST["stall_said"] = stalled
    return stalled


def loop_stalled(now=None):
    return "loop" in WORKERS and (time.time() if now is None else now) - ST["tick_at"] > LOOP_STALL_S


def _live_data(team):
    live = live_dir(team)
    return read_json(live / "data.json") if live else None


def _live_get(url):
    return json.loads(_get(url))


def _live_send(token, env, body, priority):
    import apns
    return apns.send_live(token, env, body, priority)


def live_loop():
    """The live matchup on iPhone Lock Screens (liveact.py): a pass about every 30 s. It only reads ESPN inside a
    night's window and only for accounts whose phone sent a Live Activity token, so it costs nothing otherwise."""
    time.sleep(30)
    while True:
        try:
            LIVEACT.tick()
        except Exception as e:
            log(f"live activity pass failed: {type(e).__name__}: {e}")
        time.sleep(30)


def watchdog_loop():
    while True:
        time.sleep(60)
        try:
            watchdog()
        except Exception as e:
            log(f"watchdog check failed: {type(e).__name__}: {e}")


def loop():
    import scheduler
    scheduler.build_titles, scheduler.start = sched_titles, sched_start
    time.sleep(15)
    if not live_dir():
        request_build("boot")
    elif model_changed():                         # the model changed: new data needed
        request_build("new version")
    last_sched = 0.0
    while True:
        ST["tick_at"] = time.time()
        if time.time() - last_sched >= CHECK_EVERY:
            last_sched = time.time()
            try:
                scheduler.main()
            except Exception as e:                # a bad check never stops the loop
                log(f"scheduler check failed: {type(e).__name__}: {e}")
        try:
            keep_fresh()
        except Exception as e:
            log(f"keep-fresh check failed: {e}")
        try:
            injury_watch()
        except Exception as e:
            log(f"injury watch failed: {type(e).__name__}: {e}")
        try:
            stale_alert()
        except Exception as e:
            log(f"stale check failed: {e}")
        try:
            backup_tick()
        except Exception as e:
            log(f"backup check failed: {type(e).__name__}: {e}")
        try:
            daily_tick()
        except Exception as e:
            log(f"daily push check failed: {type(e).__name__}: {e}")
        time.sleep(TICK)


# ---------------------------------------------------------------- web
class Server(ThreadingHTTPServer):
    def handle_error(self, request, client_address):
        """A request that crashed: logged as before, and sent to Sentry when SENTRY_DSN is set."""
        err = sys.exc_info()[1]
        if err is not None and not isinstance(err, (ConnectionError, TimeoutError)):
            MON.exception(err, "request")
        super().handle_error(request, client_address)


TEXT = {".html", ".js", ".css", ".json", ".webmanifest", ".svg"}
def onboard_mark():
    import onboard
    return onboard.RR_MARK


RR_MARK = onboard_mark()


def wait_page():
    """A team's very first build (about a minute). User, 2026-12-18, on the old plain navy "Getting your team ready" page:
    it is the first thing a new player sees after connecting, so it is Ryft at work: the assistant's Ice halo mark breathing,
    and the real steps of a first build ticking off as they happen in time. It checks every few seconds and opens the app
    the moment the build is done (no full-page reload flashes while it waits)."""
    import onboard
    css = ("<style>.wo{width:92px;height:92px;margin:6px auto 26px;border-radius:50%;position:relative;display:flex;align-items:center;"
           "justify-content:center;background:radial-gradient(circle at 34% 28%,#6fc3ff,#1a8cff 46%,#2f5bff 100%);"
           "box-shadow:0 18px 40px -14px rgba(26,120,255,.75),inset 0 1px 0 rgba(255,255,255,.45)}"
           ".wo svg{width:50px;height:50px}.wo:before,.wo:after{content:'';position:absolute;inset:-10px;border-radius:50%;"
           "border:1.5px solid rgba(74,163,255,.55);animation:woP 2.4s cubic-bezier(.2,.8,.2,1) infinite}"
           ".wo:after{animation-delay:1.2s}@keyframes woP{0%{transform:scale(.9);opacity:.9}100%{transform:scale(1.45);opacity:0}}"
           ".wt{text-align:center}.wt h1{font-size:30px;line-height:1.15;font-weight:700;letter-spacing:-.4px;margin:0 0 10px}"
           ".wt p{color:var(--mut);margin:0 auto 26px;max-width:320px}"
           ".ws{list-style:none;margin:0;padding:6px 0;background:var(--fill);border-radius:22px}"
           ".ws li{display:flex;align-items:center;gap:14px;min-height:54px;padding:8px 18px;position:relative;color:var(--mut);"
           "transition:color .4s}.ws li+li:before{content:'';position:absolute;top:0;left:56px;right:0;height:.5px;background:var(--sep)}"
           ".ws i{flex:none;width:24px;height:24px;border-radius:12px;border:1.5px solid var(--sep);position:relative;transition:all .4s}"
           ".ws li.on{color:var(--tx)}.ws li.on i{border-color:transparent;border-top-color:var(--acc);border-right-color:var(--acc);"
           "animation:wsS .9s linear infinite}@keyframes wsS{to{transform:rotate(360deg)}}"
           ".ws li.ok{color:var(--tx)}.ws li.ok i{border:0;background:linear-gradient(120deg,#2f5bff,#1a8cff 52%,#17b2ee);animation:none}"
           ".ws li.ok i:after{content:'';position:absolute;left:8.5px;top:5px;width:5px;height:10px;border:solid #fff;border-width:0 2.2px 2.2px 0;"
           "transform:rotate(45deg)}"
           "@media (prefers-reduced-motion:reduce){.wo:before,.wo:after,.ws li.on i{animation:none}}</style>")
    steps = ["Reading your league", "Scoring every player your way", "Lining up the week’s schedule", "Writing your first brief"]
    body = (css + "<div class=wt><div class=wo>" + RR_MARK + "</div><h1>Building your plan</h1>"
            "<p>I’m going through your league for the first time. It takes about a minute, and I’ll open it the moment it’s ready.</p>"
            "<ol class=ws>" + "".join(f"<li><i></i>{x}</li>" for x in steps) + "</ol></div>"
            "<noscript><meta http-equiv=refresh content=10></noscript>")
    js = ("var L=document.querySelectorAll('.ws li'),T=[0,14,28,44],t0;try{t0=+sessionStorage.getItem('ryft_w0')||0;}catch(e){}"
          "if(!t0||Date.now()-t0>6e5){t0=Date.now();try{sessionStorage.setItem('ryft_w0',t0);}catch(e){}}"
          "function draw(){var s=(Date.now()-t0)/1000;for(var i=0;i<L.length;i++){var n=i+1<T.length?T[i+1]:1e9;"
          "L[i].className=s>=n?'ok':(s>=T[i]?'on':'');}}draw();setInterval(draw,500);"
          "function poll(){fetch(location.pathname,{method:'HEAD',cache:'no-store',credentials:'same-origin'}).then(function(r){"
          "if(r.status!==503){for(var i=0;i<L.length;i++)L[i].className='ok';try{sessionStorage.removeItem('ryft_w0');}catch(e){}"
          "setTimeout(function(){location.reload();},450);}else setTimeout(poll,4000);}).catch(function(){setTimeout(poll,6000);});}"
          "setTimeout(poll,4000);")
    return onboard.page("Building your plan", body, "", js, nav=False).encode()



# ------------------------------------------------------------ "Do it in ESPN" (espn_write.py)
ESPN_WRITES = os.environ.get("ESPN_WRITES", "1") != "0"
EW_LOCK = threading.Lock()
EW_RECENT = {}                                  # same change asked twice within EW_REPEAT_S: answer, don't resend
EW_REPEAT_S = 120


def gamelog_api(ids_q, full=False):
    """GET /api/gamelog?ids=1,2: recent games for players the build didn't fetch (read-only, cached in gamelog.py).
    &full=1 with one id: every game he played this season (the Game log chart swipes back through them)."""
    ids = [int(x) for x in str(ids_q).split(",") if x.strip().isdigit()][:1 if full else 10]
    if not ids:
        return {"error": "no player"}, 400
    try:
        import analyze as A
        import gamelog as GL
        cfg = A.get_config()
        return {"p": GL.on_demand(cfg, ids, full=full)}, 200
    except SystemExit:
        return {"error": "The server's ESPN sign-in isn't working."}, 502
    except Exception as e:
        log(f"gamelog on demand failed: {type(e).__name__}: {e}")
        return {"error": "ESPN didn't answer."}, 502


def espn_change(req, who, team=None, cookies=None, ref=None):
    """Make one change in ESPN, read it back, log it, and start a build so the app shows it. With team, cookies and
    ref ({league, season, team}): someone's own team, with their own ESPN sign-in (Connect ESPN), in any league."""
    import espn_write as EW
    EW.DROP_SHAPE_FILE = str(DATA / "espn_drop_shape.txt")
    key = json.dumps([team, req], sort_keys=True, default=str)
    if not EW_LOCK.acquire(timeout=40):
        return {"ok": False, "error": "Another change is still going through. Try again in a moment."}
    try:
        old = EW_RECENT.get(key)
        if old and time.time() - old[0] < EW_REPEAT_S and old[1].get("ok"):
            return dict(old[1], repeat=True)
        if team is not None and not cookies:
            return {"ok": False, "connect": True, "error": "Connect your ESPN account first (Settings, Connect ESPN)."}
        try:
            import analyze as A
            cfg = A.get_config()
        except SystemExit:
            if not cookies:
                return {"ok": False, "error": "The server has no ESPN sign-in."}
            cfg = {"league": HOME["league"], "season": int(HOME["season"]), "platform": "espn"}
        if team is not None:
            ref = ref or {"league": HOME["league"], "season": HOME["season"], "team": team}
            cfg = dict(cfg, league=str(ref.get("league") or HOME["league"]),
                       season=int(ref.get("season") or HOME["season"]), team=int(ref["team"]), cookies=dict(cookies))
        try:
            res = EW.run(cfg, req)
        except EW.WriteError as e:
            res = {"ok": False, "error": str(e)}
        except Exception as e:
            res = {"ok": False, "error": f"Something went wrong ({type(e).__name__}). Check ESPN before trying again."}
        EW_RECENT[key] = (time.time(), res)
        try:
            p = DATA / "espn_writes.json"
            rows = read_json(p, []) or []
            rows = (rows + [{"at": et_now().strftime("%Y-%m-%d %H:%M:%S"), "by": who, "team": team, "req": req,
                             "res": res}])[-300:]
            write_atomic(p, json.dumps(rows, indent=1))
        except Exception as e:
            log(f"espn change log failed: {e}")
        log(f"espn change {req.get('kind')}: {'ok' if res.get('ok') else 'refused'} "
            f"{'(read back)' if res.get('verified') else ''} {res.get('msg') or res.get('error')}")
        if res.get("ok"):
            if req.get("kind") == "add" and req.get("add") is not None:
                pickup_save(req, who, team)
            if team is None:
                request_build("espn change", settle=False)
            else:
                request_refresh("espn change", None, True, team)
        return res
    finally:
        EW_LOCK.release()


LEAGUE_KIND = "league_kind.json"   # {"kind": auto | redraft | keeper | dynasty}, set in Settings > League type
LEAGUE_KINDS = ("auto", "redraft", "keeper", "dynasty")


def league_kind(team=None):
    k = str((read_json(tdir(team) / LEAGUE_KIND, {}) or {}).get("kind") or "auto")
    return k if k in LEAGUE_KINDS else "auto"


def league_kind_save(kind, team=None):
    d = tdir(team)
    d.mkdir(parents=True, exist_ok=True)
    write_atomic(d / LEAGUE_KIND, json.dumps({"kind": kind}))


AUTOPILOT = "autopilot.json"   # {"on", "by", "runs"}: the owner's in DATA_DIR, a friend's in their team folder


def autopilot_state(team=None):
    st = read_json(tdir(team) / AUTOPILOT, {}) or {}
    return {"on": bool(st.get("on")), "by": st.get("by"), "runs": list(st.get("runs") or [])[-50:]}


def autopilot_save(st, team=None):
    d = tdir(team)
    d.mkdir(parents=True, exist_ok=True)
    write_atomic(d / AUTOPILOT, json.dumps(st, indent=1))


HANDOFF_PAGES = {"/connect/yahoo"}         # the only pages the iPhone app may open signed in through /handoff


def delete_account(name):
    """Settings > Delete Account: the account, its sessions, its ESPN and Yahoo sign-ins and its phones, all gone."""
    AU.remove(name)
    for forget in (lambda: EL.forget(name), lambda: __import__("yahoo_link").forget(name)):
        try:
            forget()
        except Exception as e:
            log(f"account delete: a sign-in wasn't forgotten for {name}: {type(e).__name__}")
    with LOCK:
        write_atomic(DATA / "subs.json", json.dumps([x for x in load_subs() if x.get("user") != name]))
    log(f"account deleted by its owner: {name}")


def friend_cookies(me):
    """A friend's own ESPN sign-in (Connect ESPN), or None."""
    try:
        return EL.cookies_for(me["name"]) if me else None
    except Exception as e:
        log(f"espn link unreadable for {me and me.get('name')}: {type(e).__name__}")
        return None


def autopilot_info(me, team=None):
    """What the Settings sheet shows: on/off, whether this account can turn it on, and the last thing it did."""
    st = autopilot_state(team)
    can, why, connect = True, "", False
    # a team in another league: Autopilot isn't offered there yet (it waits on a review of ESPN's terms), so the app
    # leaves it out instead of showing a grayed-out option (2026-12-19, first outside tester)
    soon = team is not None and not isinstance(team, int)
    if not ESPN_WRITES:
        can, why = False, "Making changes in ESPN is turned off on the server."
    elif not me:
        can, why = False, "Sign in so I can set your lineup."
    elif team is not None and not isinstance(team, int):
        can, why = False, "Coming soon for your league. I’ll flag every move until then."
    elif not AUTHM.is_operator(me) and (team is None or not friend_cookies(me)):
        can, why, connect = False, "Connect your ESPN account (Settings, Your teams) so I can set your lineup.", True
    elif AUTHM.is_operator(me) and team is not None and not friend_cookies(me):
        can, why, connect = False, "This isn’t your team: setting its lineup needs its owner’s ESPN sign-in.", True
    if me and not AUTHM.is_operator(me) and team is None:
        # an account looking at the owner's team never sees the owner's Autopilot as on, or its lineup changes
        # (security review 2026-12-10, PR #46)
        return {"on": False, "can": can, "why": why, "connect": connect, "last": None, "soon": soon}
    last = next((r for r in reversed(st["runs"]) if r.get("ok") or r.get("error")), None)
    # what it did today, for the Autopilot help level's "Done for you" card on Today (2026-12-18)
    import autopilot as AP
    day = AP.et_date(time.time() * 1000)
    today = [{"at": r.get("at"), "what": r.get("what")} for r in st["runs"] if r.get("day") == day and r.get("ok") and r.get("what")]
    return {"on": st["on"] and ESPN_WRITES, "can": can, "why": why, "connect": connect, "last": last, "today": today,
            "soon": soon}


def autopilot_now(reason, team=None):
    """Right after a team's build goes live: if Autopilot is on and today's games haven't started, make today's
    lineup changes (the ones To do shows) in ESPN. A friend's team uses the ESPN sign-in of the friend who turned it
    on. Never adds, drops or claims. Never fails the build."""
    try:
        st = autopilot_state(team)
        if not st["on"] or not ESPN_WRITES:
            return
        cookies = None
        if team is not None:
            cookies = friend_cookies({"name": st.get("by")}) if st.get("by") else None
            if not cookies:
                log(f"autopilot: team {team} has no ESPN sign-in any more, skipped")
                return
        import autopilot as AP
        live = live_dir(team)
        D = read_json(live / "data.json") if live else None
        if not D:
            return
        now_ms = time.time() * 1000
        req = AP.plan(D, now_ms)
        if not req:
            return
        day = AP.et_date(now_ms)
        sent = sum(1 for r in st["runs"] if r.get("day") == day)
        if sent >= AP.MAX_SENDS_A_DAY:
            log(f"autopilot: already sent {sent} changes today, leaving the rest to the To do list")
            return
        what = AP.describe(D, req)
        res = espn_change(req, "autopilot", team, cookies)
        st = autopilot_state(team)
        st["runs"].append({"at": et_now().strftime("%Y-%m-%d %H:%M:%S"), "day": day, "what": what, "ok": bool(res.get("ok")),
                           "msg": res.get("msg"), "error": res.get("error"), "after": reason})
        st["runs"] = st["runs"][-50:]
        autopilot_save(st, team)
        log(f"autopilot{'' if team is None else f' team {team}'}: {what}: {res.get('msg') or res.get('error')}")
        if res.get("ok") and SEND_ALERTS and daily_went(team):   # before the daily update, the receipt rides in it
            alert("Lineup set", f"{what}. You can undo it in ESPN until puck drop.", "fh-auto", team)
    except Exception as e:
        log(f"autopilot failed: {type(e).__name__}: {e}")


PICKUPS = "pickups.json"   # [{"id", "at", "by"}]: players just added from the app, still to be put in the lineup
PICKUP_WAIT_S = 2 * 3600    # give up on one if ESPN's roster still doesn't show him after this long


def pickup_save(req, who, team=None):
    """An add went through from the app: remember the player so the next build can start him (pickups_now)."""
    try:
        p = tdir(team) / PICKUPS
        rows = [r for r in read_json(p, []) or [] if r.get("id") != req["add"]]
        rows.append({"id": req["add"], "at": time.time(), "by": who})
        write_atomic(p, json.dumps(rows[-10:]))
    except Exception as e:
        log(f"pickup save failed: {e}")


def pickups_now(reason, team=None):
    """Start the players you just picked up (user, 2026-12-15: "I just want it to automatically have my lineup set once
    I make the drops like if I'm making the moves obviously I want to start them"). After a build goes live with a
    player added from the app on the roster, every remaining day he plays and the lineup has room for him (an open
    spot, or in place of the lowest-projected starter who isn't playing, the same changes Roster > Lineup shows) is
    set in ESPN, day by day, re-planned on ESPN's lineup after each day like Set lineup for the week. Only changes that
    start a new player; everything else stays on the To do list. No setting: the add itself was your tap."""
    try:
        if not ESPN_WRITES:
            return
        p = tdir(team) / PICKUPS
        rows = read_json(p, []) or []
        if not rows:
            return
        import autopilot as AP
        live = live_dir(team)
        D = read_json(live / "data.json") if live else None
        if not D:
            return
        now = time.time()
        ready = [r for r in rows if AP.on_roster(D, r["id"])]
        wait = [r for r in rows if r not in ready and now - (r.get("at") or 0) < PICKUP_WAIT_S]
        write_atomic(p, json.dumps(wait))         # cleared before sending: the build each change starts won't redo it
        if not ready:
            return
        cookies = None
        if team is not None:
            by = ready[-1].get("by")
            cookies = friend_cookies({"name": by}) if by else None
            if not cookies:
                log(f"pickups: team {team} has no ESPN sign-in any more, skipped")
                return
        only = {r["id"] for r in ready}
        now_ms = now * 1000
        S = D.get("sb") or {}
        for si in range(len(S.get("dates") or [])):
            req = AP.day_plan(D, si, now_ms, only)
            if not req:
                continue
            req["pickup"] = True
            what = AP.describe(D, req)
            res = espn_change(req, "new pickup", team, cookies)
            log(f"pickups{'' if team is None else f' team {team}'}: {what}: {res.get('msg') or res.get('error')}")
            if res.get("fl"):
                AP.take_fl(D, res["fl"])          # ESPN copies a day onto later days: plan the next day on what it shows
    except Exception as e:
        log(f"pickups failed: {type(e).__name__}: {e}")


def control_facts():
    """Everything Ryft Control shows, from what the server already has: files on the volume, memory and environment
    variables. No outside calls, so opening it costs nothing extra on Railway."""
    import apns
    import backup as BK
    import control as CTL
    now = time.time()
    names = dict(league_teams())
    friends = []
    for t in friend_live_teams():
        friends.append({"name": names.get(t, f"Team {t}"), "age_min": data_age_min(t), "why": None})
    others = other_live_teams()
    for k in others:                                # other leagues' teams: their own page knows the team's name
        nm = (read_json(live_dir(k) / "data.json", {}) or {}).get("me") or k
        friends.append({"name": str(nm), "age_min": data_age_min(k), "why": ST["team_why"].get(k)})
    for k, why in list(ST["team_why"].items()):
        if k not in others:
            friends.append({"name": str(k), "age_min": None, "why": why})
    d = dict(daily_status(None))
    sf = DATA / "daily_send.json"
    if d["state"] == "sent" and sf.exists():
        d["sent_at"] = sf.stat().st_mtime
    d["hour_text"] = brief_label(alert_prefs(None))
    bst = BK._state(DATA)

    def utc(s):
        try:
            from datetime import timezone
            return datetime.strptime(s, "%Y-%m-%d %H:%M:%S").replace(tzinfo=timezone.utc).timestamp()
        except Exception:
            return None
    last = dict(bst.get("last") or {})
    if last.get("off"):
        last = {}
    if last:
        last["at"] = utc(last.get("at") or "")
    try:
        rows = json.loads(ALERT_LOG.read_text(encoding="utf-8"))
    except Exception:
        rows = []
    subs = load_subs()
    try:
        du = shutil.disk_usage(DATA)
        disk = {"free": du.free, "total": du.total}
    except OSError:
        disk = {}
    E = os.environ
    return {
        "now": now, "boot": BOOT_AT, "repo": REPO,
        "owner": {"age_min": data_age_min(None), "building": bool(ST["building"]), "last_error": ST["last_error"],
                  "login_expired": ST["login"], "runs": load_runs()[-6:]},
        "friends": friends, "daily": d,
        "backup": {"missing": BK.missing(), "last": last, "last_ok": utc(bst.get("last_ok") or ""),
                   "fails": int(bst.get("fails") or 0), "keep_days": BK.KEEP_DAYS,
                   "bucket": (E.get("BACKUP_BUCKET") or "").strip()},
        "errors": recent_errors(),
        "sentry": {"dsn": bool(MON.DSN), "on": MON.on()},
        "uptime": dict(UPTIME_HIT),
        "deploy": {"sha": E.get("RAILWAY_GIT_COMMIT_SHA") or "", "msg": E.get("RAILWAY_GIT_COMMIT_MESSAGE") or "",
                   "branch": E.get("RAILWAY_GIT_BRANCH") or "", "project_id": E.get("RAILWAY_PROJECT_ID") or "",
                   "region": E.get("RAILWAY_REPLICA_REGION") or ""},
        "disk": disk,
        "espn": {"set": bool(E.get("ESPN_S2") or E.get("ESPN_2")) and bool(E.get("SWID")), "expired": ST["login"],
                 "league": HOME["league"], "team": OWNER_TEAM},
        "push": {"on": SEND_ALERTS, "phones": len(subs),
                 "recent": [{"at": r.get("at"), "title": r.get("title"), "n": len(r.get("phones") or []),
                             "ok": sum(1 for x in r.get("phones") or [] if x.get("ok"))} for r in rows[-5:]]},
        "apns": {"configured": apns.configured(), "team_id": (E.get("APNS_TEAM_ID") or "").strip(),
                 "devices": sum(1 for x in subs if x.get("apns"))},
        "secrets": CTL.secrets_set(E),
    }


def public_record():
    """Ryft's public track record (/record): every team's history/record.json merged (trackrecord.py). Those files hold
    weeks, NHL player names and points only, never a team, league or manager, so this is safe to show signed out."""
    import trackrecord as TR
    files = [DATA / "history" / TR.FILE] + sorted(TEAMS.glob("*/state/history/" + TR.FILE))
    key = tuple((str(f), f.stat().st_mtime_ns) for f in files if f.exists())
    if PUBLIC_RECORD.get("key") != key:
        PUBLIC_RECORD.update(key=key, data=TR.collect([f for f in files if f.exists()]))
    return PUBLIC_RECORD["data"]


PUBLIC_RECORD = {}


UPTIME_HIT = {"last_at": None}                 # the outside uptime check's last visit to /health (memory only)


def owner_page(name):
    """The owner's private pages (never published, never in the app): the backtest report and the track record."""
    hist = DATA / "history"
    if name == "backtest":
        p = hist / "backtest.md"
        return p.read_text(encoding="utf-8") if p.exists() else "No backtest yet: it is written by the next build."
    if name == "lifetime":
        p = hist / "lifetime.json"
        return p.read_text(encoding="utf-8") if p.exists() else "{}"
    if name == "selfcheck":
        import selfcheck as SC
        return SC.report(read_json(DATA / "selfcheck.json") or [])
    if name == "accuracy":
        import accuracy as AC
        return AC.report(DATA / "accuracy")
    if name == "backups":
        import backup as BK
        return BK.report(DATA)
    if name == "espn":
        p = DATA / "espn_writes.json"
        return p.read_text(encoding="utf-8") if p.exists() else "No changes made in ESPN from the app yet."
    return None


def my_teams(me):
    """Settings > Your teams: [{key, name, league, platform, active, ready}] for a signed-in account. Names come from
    the team record (Connect saves them) or, in the operator's league, from the live page."""
    if not me:
        return []
    names = dict(league_teams(include_me=True))
    lname = ((read_json(live_dir() / "data.json") or {}).get("league") if live_dir() else None) or "Your league"
    out = []
    for t in me.get("teams") or []:
        home = is_home(t)
        name = t.get("name") or (names.get(int(t["team"])) if home else None) or f"Team {t['team']}"
        folder = (None if str(t["team"]) == str(OWNER_TEAM) else int(t["team"])) if home else okey(t)
        out.append({"key": AUTHM.ref_key(t), "name": name, "platform": (t.get("platform") or "espn").lower(),
                    "league": t.get("league_name") or (lname if home else "League " + str(t.get("league"))),
                    "active": AUTHM.ref_key(t) == me.get("active_key"), "ready": live_dir(folder) is not None,
                    "why": None if home else ST["team_why"].get(folder)})
    return out


def connect_options():
    """Which platforms "Add a team" offers, and where each one starts."""
    import yahoo_link
    return {"espn": "/connect/espn", "yahoo": "/connect/yahoo" if yahoo_link.configured() else None}


YAHOO_FOUND = {}                           # account -> the Yahoo teams its last sign-in found (Add only takes these)


def plain_page(title, sub="", dock="", script="", home="/", glyph="link", tint="blue", body=""):
    """A small setup page (Yahoo connect steps, errors) in the shared onboarding look (onboard.py): centered hero,
    buttons pinned at the bottom, and the Back bar (the Home Screen app has no browser bar)."""
    import onboard
    return onboard.page(title, onboard.hero(glyph, title, sub, tint) + body, dock, script, home=home).encode()


def yahoo_pick_page(found):
    from html import escape
    import onboard
    rows = []
    for t in found:
        sub = escape(t["league_name"]) + (" &middot; " + escape(t["why"]) if t.get("why") else "")
        k = escape(f"{t['league']}.t.{t['team']}", True)
        inner = (f"<span class='tile' style='background:#6a2ee0'>{escape(t['name'][:1].upper())}</span><div class='m'>"
                 f"<div class='t'>{escape(t['name'])}</div><div class='s'>{sub}</div></div>")
        rows.append(f"<button class='row' data-k='{k}'>{inner}<span class='chev'></span></button>" if t["supported"] else
                    f"<div class='row off'>{inner}</div>")
    if not rows:
        return plain_page("No Yahoo team found", "We didn’t find a Yahoo hockey team for this season on that Yahoo "
                          "account.", "<a class=btn href='/'>Back to the App</a>", glyph="warn", tint="orange")
    js = ("document.querySelectorAll('[data-k]').forEach(function(b){b.onclick=function(){b.disabled=true;"
          "fetch('/api/connect/yahoo/teams',{method:'POST',credentials:'same-origin',headers:{'Content-Type':"
          "'application/json'},body:JSON.stringify({keys:[b.dataset.k]})}).then(function(r){return r.json();})"
          ".then(function(j){if(j.ok)location.replace('/');else{b.disabled=false;"
          "document.getElementById('err').textContent=j.error||'That didn’t work.';}});};});")
    body = (onboard.hero("list", "Pick your Yahoo team", "Tap a team to add it. You can add more later in Settings.",
                         "purple", small=True)
            + "<div class=card>" + "".join(rows) + "</div><p id='err' class='msg'></p>")
    return onboard.page("Pick your Yahoo team", body, "<a class=lk href='/'>Skip for Now</a>", js).encode()


def yahoo_redirect(handler):
    host = handler.headers.get("X-Forwarded-Host") or handler.headers.get("Host") or ""
    return os.environ.get("YAHOO_REDIRECT_URI") or f"https://{host}/connect/yahoo/callback"


def cant_read_page(why, teams):
    """The page for a team in another league that can't be read (no login saved, or it expired): say why, and offer
    to connect again or switch to a team that works."""
    from html import escape
    import onboard
    other = "".join(f"<button class=row data-k='{escape(t['key'], True)}'><div class=m><div class=t>Switch to "
                    f"{escape(t['name'])}</div></div><span class=chev></span></button>"
                    for t in teams if t["ready"] and not t["active"])
    body = (onboard.hero("warn", "We can't read this team yet", escape(why[:1].upper() + why[1:]) + ".", "orange")
            + (f"<div class=card>{other}</div>" if other else ""))
    js = ("document.querySelectorAll('[data-k]').forEach(function(b){b.onclick=function(){fetch('/api/team',"
          "{method:'POST',credentials:'same-origin',headers:{'Content-Type':'application/json'},"
          "body:JSON.stringify({key:b.dataset.k})}).then(function(){location.replace('/');});};});")
    foot = ("<a class=btn href='/?again=1'>Try Again</a>" if why == FIRST_FAIL_WHY
            else "<a class=btn href='/connect/espn'>Connect ESPN Again</a>")
    return onboard.page("We can't read this team yet", body, foot, js, nav=False).encode()


def onboard_page(connect):
    """The only page an open sign-up sees until it connects a team: pick ESPN or Yahoo (onboard.py look)."""
    import onboard
    ya = (f"<a class='row' href='{connect['yahoo']}'>{onboard.brand_tile('yahoo')}<div class='m'>"
          "<div class='t'>Yahoo Fantasy</div><div class='s'>Sign in with Yahoo</div></div><span class='chev'></span></a>"
          if connect.get("yahoo") else
          f"<div class='row off'>{onboard.brand_tile('yahoo')}<div class='m'><div class='t'>Yahoo Fantasy"
          "</div><div class='s'>Coming soon</div></div></div>")
    body = (onboard.hero("app", "Add your team", "Connect the league you play in. I’ll have your plan ready about a minute later.")
            + "<div class=card><a class='row' href='" + connect.get("espn", "/connect/espn") + "'>" + onboard.brand_tile("espn")
            + "<div class='m'><div class='t'>ESPN Fantasy</div><div class='s'>Sign in to ESPN once</div></div>"
            "<span class='chev'></span></a>" + ya + "</div>"
            "<p class=note>Head-to-head points and categories leagues for now. Roto is next.</p>")
    js = ("document.getElementById('out').onclick=function(){fetch('/api/logout',{method:'POST',credentials:'same-origin',"
          "headers:{'Content-Type':'application/json'},body:'{}'}).then(function(){location.replace('/login');});};")
    return onboard.page("Add your team", body, "<button class=lk id=out type=button>Sign Out</button>", js,
                        nav=False).encode()


def invite_page():
    import html
    import onboard
    taken = AU.teams()
    opts = "".join(f"<option value={t}>{html.escape(n)}{' (has an account)' if t in taken else ''}</option>"
                   for t, n in sorted(league_teams(), key=lambda x: x[1].lower()))
    body = (onboard.hero("link", "Invite a friend", "Their app shows their own team: plan, lineup fixes and alerts. "
                         "The link works once, for 7 days.", "green")
            + "<div class=card><label><span>Their team</span><select id=t style='flex:1;min-width:0;font:inherit;"
            "color:var(--acc);background:none;border:0;padding:14px 0;text-align:right;direction:rtl;outline:none'>"
            "<option value=''>None (sees yours)</option>" + opts + "</select></label></div>"
            "<div id=res hidden class=card style='text-align:center;padding:18px'><div id=c style='font:600 26px "
            "ui-monospace,monospace;letter-spacing:2px'></div><div id=u style='color:var(--mut);font-size:13px;"
            "word-break:break-all;margin-top:6px'></div></div><p class=msg id=m></p>")
    js = ("var L='',b=document.getElementById('b'),sh=document.getElementById('sh');"
          "b.onclick=function(){fetch('/api/invite',{method:'POST',headers:{'Content-Type':'application/json'},"
          "body:JSON.stringify(t.value?{team:+t.value}:{})}).then(function(r){return r.json()}).then(function(j){"
          "if(!j.code){m.textContent=j.error;return}L=location.origin+'/join?code='+j.code;c.textContent=j.code;"
          "u.textContent=L;res.hidden=false;sh.hidden=false;b.className='lk';b.textContent='Make Another Link'})};"
          "sh.onclick=function(){var x='Here’s the fantasy hockey app I’ve been using. Open this on your "
          "iPhone in Safari, make an account, then tap Share > Add to Home Screen. The link works once, for 7 days.';"
          "if(navigator.share)navigator.share({title:'Ryft',text:x,url:L}).catch(function(){});"
          "else navigator.clipboard.writeText(x+' '+L).then(function(){sh.textContent='Copied'})}")
    dock = "<button class=btn id=sh hidden>Send the Link</button><button class=btn id=b>Make an Invite Link</button>"
    return onboard.page("Invite a friend", body, dock, js).encode()


def league_teams(include_me=False):
    """[(id, name)] of the other teams in the owner's league, from the live page's data."""
    live = live_dir()
    d = read_json(live / "data.json") if live else None
    return [(int(t["id"]), str(t.get("name") or f"Team {t['id']}")) for t in (d or {}).get("teams") or []
            if isinstance(t, dict) and str(t.get("id", "")).isdigit() and (include_me or not t.get("me"))]


# Reachable without signing in even when AUTH=1: the sign-in page and its API, plus what iOS needs to put the app on the
# home screen (manifest, icons, service worker). None of these carry league data.
OPEN_PATHS = {"/health", "/record", "/api/record", "/privacy", "/login", "/join", "/api/login", "/api/signup", "/api/logout", "/api/me", "/manifest.webmanifest", "/sw.js",
              "/icon.svg", "/handoff"}
# The iPhone app (native/): its screens are bundled in the app and served from this origin, and it signs in with a token
# it keeps (Authorization: Bearer), never a cookie. Only these origins get CORS answers. Another app's web view can't
# borrow a session: it has neither our cookie (each app has its own web storage) nor the app's token.
APP_ORIGINS = {"capacitor://localhost"}
APP_COOKIE = "fh_app"                     # set only inside the app's sign-in browser (Yahoo): "/" then returns to the app
APP_RETURN = "ryft://connected"


def is_open(path):
    return path in OPEN_PATHS or (path.endswith(".png") and "/" not in path.lstrip("/"))


class Handler(BaseHTTPRequestHandler):
    server_version = "FantasyHockey"
    protocol_version = "HTTP/1.1"                 # keep the connection open between requests (1.0 closed it every time)

    def log_message(self, *a):
        pass

    def https(self):
        return (self.headers.get("X-Forwarded-Proto") or "").lower() == "https"

    def send(self, code, body, ctype, extra=None):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.security_headers()
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def app_origin(self):
        """The iPhone app's origin when the request comes from it, else None."""
        o = self.headers.get("Origin")
        return o if o in APP_ORIGINS else None

    def security_headers(self):
        if self.app_origin():
            self.send_header("Access-Control-Allow-Origin", self.app_origin())
            self.send_header("Vary", "Origin")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "same-origin")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Content-Security-Policy", "frame-ancestors 'none'")
        if self.https():
            self.send_header("Strict-Transport-Security", "max-age=31536000")

    def json(self, obj, code=200, extra=None):
        self.send(code, json.dumps(obj).encode(), "application/json", dict({"Cache-Control": "no-store"}, **(extra or {})))

    # ------------------------------------------------------------ who is asking
    def client_ip(self):
        xff = self.headers.get("X-Forwarded-For")
        return xff.split(",")[-1].strip() if xff else self.client_address[0]   # last hop = added by Railway's proxy

    def token(self):
        """The session token: the web app's cookie, or the iPhone app's Authorization: Bearer header."""
        tok = AUTHM.token_from(self.headers.get("Cookie"))
        if not tok:
            a = self.headers.get("Authorization") or ""
            if a[:7].lower() == "bearer ":
                tok = a[7:].strip() or None
        return tok

    def user(self):
        try:
            return AU.session(self.token())
        except Exception:
            return None

    @staticmethod
    def team(me):
        """The team this account sees: None for the owner's team, a team id for a friend's team in the operator's
        league, or a folder name (okey) for a team in another league or on another platform."""
        act = me and me.get("active")
        if act and not is_home(act):
            return okey(act)
        t = me and me.get("team")
        if me and me.get("operator") and act and is_home(act) and str(act.get("team")) != str(OWNER_TEAM):
            t = int(act["team"])                  # the operator looking at another team in the league
        return t if t is not None and t != OWNER_TEAM else None

    def same_origin(self):
        """A POST must come from this app's own pages (blocks other sites posting with your cookie)."""
        if "application/json" not in (self.headers.get("Content-Type") or ""):
            return False
        origin = self.headers.get("Origin")
        if origin in APP_ORIGINS:                 # the iPhone app: signs in with its own token, not a cookie
            return True
        if not origin or origin == "null":
            return origin is None                 # no Origin header: not a browser cross-site request
        host = self.headers.get("X-Forwarded-Host") or self.headers.get("Host") or ""
        return urlparse(origin).netloc == host

    def yahoo_get(self, path):
        """Add a team > Yahoo: send the signed-in person to Yahoo, then list their Yahoo hockey teams to pick from."""
        import yahoo_link
        me = self.user()
        nostore = {"Cache-Control": "no-store"}
        if not me:
            return self.send(303, b"", "text/plain", dict(nostore, Location="/login?next=/connect/yahoo"))
        if not yahoo_link.configured():
            return self.send(200, plain_page("Yahoo is coming soon", "We’re waiting on Yahoo to approve the app. You can add an ESPN team now.",
                             "<a class=btn href='/connect/espn'>Connect ESPN</a>", glyph="warn", tint="purple"), "text/html; charset=utf-8", nostore)
        if path == "/connect/yahoo":
            return self.send(303, b"", "text/plain",
                             dict(nostore, Location=yahoo_link.start_url(me["name"], yahoo_redirect(self))))
        q = parse_qs(urlparse(self.path).query)
        try:
            if q.get("error"):
                raise ValueError("Yahoo sign-in was cancelled")
            yahoo_link.finish(me["name"], q.get("state", [""])[0], q.get("code", [""])[0], yahoo_redirect(self))
            YAHOO_FOUND[me["name"]] = yahoo_link.my_teams(me["name"])
        except Exception as e:
            log(f"yahoo connect failed for {me['name']}: {type(e).__name__}: {e}")
            from html import escape
            msg = str(e) if isinstance(e, ValueError) else "Yahoo didn't answer properly"
            return self.send(200, plain_page("That didn’t work", f"{escape(msg)}.", "<a class=btn href='/connect/yahoo'>Try Again</a>",
                                        glyph="warn", tint="orange"),
                             "text/html; charset=utf-8", nostore)
        return self.send(200, yahoo_pick_page(YAHOO_FOUND[me["name"]]), "text/html; charset=utf-8", nostore)
    # ------------------------------------------------------------ Connect ESPN (espn_link.py)
    def connect_who(self, t, me=None):
        """The account connecting: the signed-in one, else the one the connect token names."""
        me = me or self.user()
        if me:
            return me["name"]
        name = EL.token_name(t)
        return name if name and name in AU.users() else None

    def origin(self):
        return ("https" if self.https() else "http") + "://" + (self.headers.get("X-Forwarded-Host")
                                                                 or self.headers.get("Host") or "localhost")

    def connect_teams(self, name, cookies=None):
        """{teams: the ESPN hockey teams this login owns, have: the account's teams}, or {error}."""
        ck = cookies or EL.cookies_for(name)
        if not ck:
            return {"error": "Connect ESPN first."}
        try:
            teams = ELM.discover(ck["espn_s2"], ck["SWID"])
        except ELM.LinkError as e:
            return {"error": str(e)}
        u = AU.users().get(name) or {}
        return {"teams": teams, "have": AUTHM.teams_of(u, AU.home), "at": EL.info(name).get("at")}

    def connect_get(self, path):
        q = parse_qs(urlparse(self.path).query)
        name = self.connect_who(q.get("t", [""])[0])
        if not name:
            return self.json({"error": "sign in"}, 401)
        if path.endswith("/teams"):
            res = self.connect_teams(name)
            return self.json(res, 400 if res.get("error") else 200)
        tok = EL.token(name)
        page = f"{self.origin()}/connect/espn?t={tok}"
        return self.json(dict(EL.info(name), name=name, t=tok, page=page, yahoo=bool(connect_options().get("yahoo")),
                              bookmarklet=ELM.bookmarklet(self.origin(), tok)))

    def connect_post(self, route, body, me):
        name = self.connect_who(body.get("t"), me)
        if not name:
            return self.json({"error": "sign in"}, 401)
        if route == "/api/connect/espn/forget":
            EL.forget(name)
            log(f"espn disconnected: {name}")
            return self.json({"ok": True})
        if route == "/api/connect/espn":
            key = "connect:" + self.client_ip()
            if AU._limited(key):
                return self.json({"error": "Too many tries. Wait a few minutes."}, 429)
            try:
                s2, swid = ELM.clean(body.get("s2"), body.get("swid"))
            except ELM.LinkError as e:
                AU._fail(key)
                return self.json({"error": str(e)}, 400)
            res = self.connect_teams(name, {"espn_s2": s2, "SWID": swid})
            if res.get("error"):
                AU._fail(key)
                return self.json(res, 400)
            EL.save(name, s2, swid)
            log(f"espn connected: {name} ({len(res['teams'])} hockey team(s))")
            return self.json(dict(res, ok=True, at=EL.info(name).get("at")))
        # /api/connect/espn/teams: add the picked teams, only ones this ESPN login really owns
        res = self.connect_teams(name)
        if res.get("error"):
            return self.json(res, 400)
        owned = {(t["league"], t["team"]): t for t in res["teams"]}
        want = [owned[k] for k in {(str(x.get("league")), str(x.get("team")))
                                   for x in (body.get("teams") or []) if isinstance(x, dict)} if k in owned]
        if any(not ELM.supported(t) for t in want):         # head-to-head points / categories only, never half-advised
            return self.json({"error": "Only head-to-head points and categories leagues work for now. Leave the others unticked."}, 400)
        if AUTHM.is_open_signup(AU.users().get(name)) and any(is_home(t) for t in want):
            # the operator's own league stays invite-only (Jack, 2026-12-09: no one else in his league until next season)
            return self.json({"error": "Teams in that league join by invite for now."}, 400)
        refs = [dict({k: t[k] for k in ("platform", "league", "season", "team", "league_name")}, name=t["team_name"])
                for t in want]
        n = AU.add_teams(name, refs)
        log(f"espn teams added for {name}: {n}")
        return self.json({"ok": True, "added": n})

    def signed_in(self, tok):
        """The answer to a sign-in: the iPhone app also gets the token itself (it keeps it in the Keychain and sends it
        as Authorization: Bearer). Web pages only ever get the HttpOnly cookie."""
        return {"ok": True, "token": tok} if self.app_origin() else {"ok": True}

    def public_post(self, route, body, me):
        """Add a team > Public league link: no ESPN sign-in. /public lists the league's teams, /public/teams adds one."""
        if not me:
            return self.json({"error": "Sign in first."}, 401)
        key = "public:" + self.client_ip()
        if AU._limited(key):
            return self.json({"error": "Too many tries. Wait a few minutes."}, 429)
        try:
            teams = ELM.public_league(body.get("link") or body.get("league"), HOME["season"])
        except ELM.LinkError as e:
            AU._fail(key)
            return self.json({"error": str(e)}, 400)
        u = AU.users().get(me["name"]) or {}
        if route == "/api/connect/espn/public":
            return self.json({"teams": teams, "have": AUTHM.teams_of(u, AU.home)})
        t = next((x for x in teams if x["team"] == str(body.get("team"))), None)
        if not t:
            return self.json({"error": "Pick your team from the list."}, 400)
        if t["why"]:
            return self.json({"error": "Only head-to-head points and categories leagues work for now."}, 400)
        if is_home(t) and AUTHM.is_open_signup(u):
            return self.json({"error": "Teams in that league join by invite for now."}, 400)
        ref = dict({k: t[k] for k in ("platform", "league", "season", "team", "league_name")}, name=t["team_name"],
                   public=True)
        n = AU.add_teams(me["name"], [ref])
        log(f"public espn team added for {me['name']}: {n}")
        return self.json({"ok": True, "added": n})

    def do_HEAD(self):
        self.do_GET()

    def do_OPTIONS(self):
        """CORS preflight, for the iPhone app's origin only."""
        if not self.app_origin():
            return self.send(405, b"", "text/plain")
        return self.send(204, b"", "text/plain", {"Access-Control-Allow-Methods": "GET, POST",
                                                  "Access-Control-Allow-Headers": "Authorization, Content-Type",
                                                  "Access-Control-Max-Age": "600"})

    def do_POST(self):
        route = urlparse(self.path).path
        if route not in ("/api/refresh", "/api/subscribe", "/api/login", "/api/signup", "/api/logout", "/api/invite",
                         "/api/alerts/test", "/api/alerts/prefs", "/api/espn", "/api/autopilot", "/api/users/remove", "/api/team",
                         "/api/team/remove", "/api/connect/yahoo/teams", "/api/connect/espn", "/api/connect/espn/teams",
                         "/api/connect/espn/forget", "/api/signups", "/api/client-error", "/api/push/check", "/api/league-kind",
                         "/api/connect/espn/public", "/api/connect/espn/public/teams", "/api/handoff",
                         "/api/account/delete", "/api/brief/seen", "/api/live/token", "/api/live/prefs",
                         "/api/live/restart", "/api/feedback", "/api/reset/ask", "/api/reset", "/api/reset/make"):
            return self.json({"error": "not found"}, 404)
        try:
            n = int(self.headers.get("Content-Length") or 0)
            if n > 65536:
                self.close_connection = True
                return self.json({"error": "too large"}, 413)
            body = json.loads(self.rfile.read(n) or b"{}")   # read all of it: leftovers would break the next request
            if not isinstance(body, dict):
                body = {}
        except Exception:
            body = {}
        # Checked whenever a cookie could matter: the sign-in routes, and everything once sign-in is required.
        # (With AUTH off /api/refresh and /api/subscribe stay exactly as before: open to the app, no cookie involved.)
        # Every POST must come from the app's own pages (since friends' teams, 2026-12-10: refresh and subscribe too,
        # so another site can't start builds or link phones; AUTH=1 is what keeps out someone with the address).
        if not self.same_origin():
            return self.json({"error": "forbidden"}, 403)
        if route == "/api/push/check":                       # the iPhone app's push sign-up, step by step, in the log
            st = re.sub(r"[^\w .:/()-]", "", str(body.get("step") or ""))[:80]
            tok = str(body.get("token") or "")
            who = self.user()
            log(f"iPhone push check ({who and who.get('name')}): {st}" + (f" token ...{tok[-10:]}" if tok else "")
                + (f" error {str(body.get('error'))[:120]}" if body.get("error") else ""))
            return self.json({"ok": True})
        if route == "/api/client-error":                     # the app's script errors -> Sentry (off without SENTRY_DSN)
            MON.client_error(body)
            return self.json({"ok": True})
        if route == "/api/login":
            tok, why = AU.login(str(body.get("name") or "")[:120], str(body.get("password") or "")[:200],
                                self.client_ip())
            if not tok:
                msg = "Too many tries. Wait a few minutes." if why == "slow down" else "That email and password don’t match."
                return self.json({"error": msg}, 429 if why == "slow down" else 401)
            return self.json(self.signed_in(tok), extra={"Set-Cookie": AUTHM.cookie_header(tok, self.https())})
        if route == "/api/signup":
            # new accounts: email + first name (the email signs in); an older client may still send a username
            name = str(body.get("email") or body.get("name") or "")[:120]
            pw, first = str(body.get("password") or "")[:200], str(body.get("first") or "")[:60]
            if str(body.get("code") or "").strip():
                tok, msg = AU.signup(body.get("code"), name, pw, self.client_ip(), first=first)
            elif not signups()["open"]:
                tok, msg = None, "Joining is by invite for now. Ask someone who uses the app for a link."
            else:
                tok, msg = AU.signup_open(name, pw, self.client_ip(), SIGNUP_CAP, first=first)
            if not tok:
                return self.json({"error": msg}, 400)
            log(f"new account: {AUTHM.norm_name(name)}{'' if body.get('code') else ' (open sign-up)'}")
            return self.json(self.signed_in(tok), extra={"Set-Cookie": AUTHM.cookie_header(tok, self.https())})
        if route == "/api/logout":
            AU.logout(self.token())
            return self.json({"ok": True}, extra={"Set-Cookie": AUTHM.cookie_header("", self.https(), clear=True)})
        if route == "/api/reset/ask":                           # sign-in page: Forgot password?
            name = AU.reset_ask(str(body.get("email") or "")[:120], self.client_ip())
            if name:
                u = AU.users().get(name) or {}
                log(f"password reset asked: {name}")
                alert("Password reset asked", f"{u.get('first') or name} forgot their password. Settings, Friends, "
                      f"tap {u.get('first') or 'them'}, Reset password, then text them the link.", "fh-reset")
            # the same answer whether or not the account exists
            return self.json({"ok": True})
        if route == "/api/reset":                               # the reset link's page: set a new password
            tok, msg = AU.reset_use(body.get("code"), str(body.get("password") or "")[:200], self.client_ip())
            if not tok:
                return self.json({"error": msg}, 400)
            return self.json(self.signed_in(tok), extra={"Set-Cookie": AUTHM.cookie_header(tok, self.https())})
        me = self.user()
        if route == "/api/feedback":                             # Settings > Send feedback (open to every account)
            if not me:
                return self.json({"error": "Sign in first."}, 401)
            text = " ".join(str(body.get("text") or "").split())[:2000]
            if len(text) < 2:
                return self.json({"error": "Write a few words first."}, 400)
            return self.json(feedback_add(me, text, str(body.get("where") or "")[:40]))
        if route == "/api/handoff":                              # iPhone app -> a server page (Yahoo sign-in)
            if not me:
                return self.json({"error": "Sign in first."}, 401)
            nxt = str(body.get("next") or "")
            if nxt not in HANDOFF_PAGES:
                return self.json({"error": "not allowed"}, 400)
            return self.json({"url": f"{self.origin()}/handoff?c={AU.handoff(me['name'])}&next={nxt}"})
        if route == "/api/account/delete":                       # Settings > Delete Account (App Store rule 5.1.1)
            if not me:
                return self.json({"error": "Sign in first."}, 401)
            if AUTHM.is_operator(me):
                return self.json({"error": "The owner account runs the app and can’t be deleted here."}, 400)
            if str(body.get("confirm") or "") != "delete":
                return self.json({"error": "Confirm first."}, 400)
            delete_account(me["name"])
            return self.json({"ok": True}, extra={"Set-Cookie": AUTHM.cookie_header("", self.https(), clear=True)})
        if route == "/api/connect/yahoo/teams":                  # add the Yahoo teams picked after signing in
            if not me:
                return self.json({"error": "Sign in first."}, 401)
            found = {f"{t['league']}.t.{t['team']}": t for t in YAHOO_FOUND.get(me["name"]) or [] if t["supported"]}
            pick = [found[k] for k in body.get("keys") or [] if k in found]
            if not pick:
                return self.json({"error": "Sign in with Yahoo again, then pick a team."}, 400)
            n = AU.add_teams(me["name"], [{k: v for k, v in t.items() if k not in ("supported", "why")} for t in pick])
            log(f"yahoo: {me['name']} added {n} team(s)")
            return self.json({"ok": True, "added": n})
        if route.startswith("/api/connect/espn/public"):
            return self.public_post(route, body, me)
        if route.startswith("/api/connect/espn"):
            return self.connect_post(route, body, me)
        if route in ("/api/team", "/api/team/remove"):          # Settings > Your teams: switch, or take one off
            if not me:
                return self.json({"error": "Sign in first."}, 401)
            key = str(body.get("key") or "")[:200]
            ok = (AU.set_active if route == "/api/team" else AU.remove_team)(me["name"], key)
            if not ok:
                return self.json({"error": "That team isn't on your account." if route == "/api/team"
                                  else "You need at least one team."}, 400)
            me = self.user()
            team = self.team(me)
            if live_dir(team) is None:                                 # first look: start building it
                request_refresh("switch", None, True, team)
            return self.json({"ok": True, "teams": my_teams(me)})
        if route == "/api/signups":                              # operator: open sign-up on or off (Settings)
            if not me or not AUTHM.is_operator(me):
                return self.json({"error": "owner only"}, 403)
            if body.get("open") and not AUTH_ON:
                return self.json(dict(signups(), error="Turn on required sign-in (AUTH=1) first."), 400)
            write_atomic(DATA / "signups.json", json.dumps({"open": bool(body.get("open")), "by": me["name"],
                                                            "at": int(time.time())}))
            log(f"open sign-up turned {'on' if body.get('open') else 'off'} by {me['name']}")
            return self.json(dict(signups(), ok=True))
        if me and me.get("no_team") and route == "/api/live/token":
            # the iPhone app hands over its Live Activity token once, right after sign-up, while the account is still on
            # Add your team: keep it (it shows nothing until a team is added; live_team), or the first night is missed
            ok = LIVEACT.save_token(me["name"], None, str(body.get("kind") or ""), body.get("token"),
                                    str(body.get("env") or ""), body.get("id"))
            return self.json({"ok": ok}, 200 if ok else 400)
        if me and me.get("no_team") and route not in ("/api/team", "/api/team/remove"):
            return self.json({"error": "Add your team first.", "onboard": True}, 403)
        if route == "/api/users/remove":
            if not me or not AUTHM.is_operator(me):
                return self.json({"error": "owner only"}, 403)
            name = AUTHM.norm_name(body.get("name"))
            if not AU.remove(name):
                return self.json({"error": "No such friend."}, 404)
            with LOCK:                                    # their phones stop getting alerts
                write_atomic(DATA / "subs.json", json.dumps([x for x in load_subs() if x.get("user") != name]))
            log(f"account removed: {name}")
            return self.json({"ok": True, "users": AU.members()})
        if route == "/api/reset/make":                           # owner: a one-time reset link for a friend
            if not me or not AUTHM.is_operator(me):
                return self.json({"error": "owner only"}, 403)
            code = AU.reset_code(str(body.get("name") or ""))
            if not code:
                return self.json({"error": "No such friend."}, 404)
            return self.json({"ok": True, "link": f"{self.origin()}/login?reset={code}"})
        if route == "/api/invite":
            if not me or not AUTHM.is_operator(me):
                return self.json({"error": "owner only"}, 403)
            team = body.get("team")
            if team is not None:
                if not str(team).isdigit() or int(team) not in {t for t, _ in league_teams()}:
                    return self.json({"error": "That team isn't in your league."}, 400)
                team = int(team)
            return self.json({"code": AU.invite(me["name"], team)})
        if route == "/api/espn":
            # changes your real ESPN team: always the owner, signed in, whatever AUTH says
            if not ESPN_WRITES:
                return self.json({"ok": False, "error": "Making changes in ESPN is turned off on the server."}, 403)
            if not me:
                return self.json({"ok": False, "signin": True, "owner": AU.has_owner(),
                                  "error": "Sign in to make changes in ESPN."}, 401)
            team = self.team(me)
            if team is None and AUTHM.is_operator(me):
                return self.json(espn_change(body, me["name"]))          # the owner's own team, the server's login
            # anyone else's team (or the owner looking at another one): only with this account's own ESPN sign-in
            # (Connect ESPN), never the owner's, and only the team this account is looking at
            act = me.get("active") if me.get("active") and not is_home(me["active"]) else None
            if act and (act.get("platform") or "espn") != "espn":
                return self.json({"ok": False, "error": "Changes from the app work for ESPN teams only, for now."}, 403)
            cookies = friend_cookies(me)
            if team is None or not cookies:
                return self.json({"ok": False, "connect": True,
                                  "error": "Connect your ESPN account first (Settings, Connect ESPN). Then the app "
                                           "can make changes in your own team."}, 403)
            return self.json(espn_change(body, me["name"], team, cookies, act))
        if route == "/api/autopilot":
            # Autopilot changes your real ESPN lineup: the owner, signed in, like /api/espn
            team = self.team(me)
            info = autopilot_info(me, team)
            if not info["can"]:
                return self.json(dict(info, ok=False, error=info["why"]), 403)
            st = autopilot_state(team)
            st["on"] = bool(body.get("on"))
            st["by"] = me["name"]
            autopilot_save(st, team)
            log(f"autopilot{'' if team is None else f' team {team}'} turned {'on' if st['on'] else 'off'} by {me['name']}")
            if st["on"]:
                threading.Thread(target=autopilot_now, args=("turned on", team), daemon=True).start()
            return self.json(dict(autopilot_info(me, team), ok=True))
        if AUTH_ON and not me:
            return self.json({"error": "sign in"}, 401)
        if route == "/api/live/token":                      # iPhone app: Live Activity push tokens (liveact.py)
            ok = LIVEACT.save_token(me and me["name"], self.team(me), str(body.get("kind") or ""),
                                    body.get("token"), str(body.get("env") or ""), body.get("id"))
            return self.json({"ok": ok}, 200 if ok else 400)
        if route == "/api/live/prefs":                      # Settings > Live Activity switch
            LIVEACT.set_on(me and me["name"], bool(body.get("on")))
            return self.json(dict(LIVEACT.status(me and me["name"]), ok=True))
        if route == "/api/live/restart":                    # Settings > Live Activity > Start now
            LIVEACT.restart(me and me["name"])
            return self.json(dict(LIVEACT.status(me and me["name"]), ok=True))
        if route == "/api/league-kind":                     # Settings > League type (keeper / dynasty), this team only
            team = self.team(me)
            kind = str(body.get("kind") or "auto").lower()
            if kind not in LEAGUE_KINDS:
                return self.json({"ok": False, "error": "Unknown league type."}, 400)
            league_kind_save(kind, team)
            log(f"league type{'' if team is None else f' team {team}'} set to {kind} by {me and me['name']}")
            return self.json(dict(request_refresh("league type", None, True, team), ok=True, kind=kind))
        if route == "/api/subscribe":
            return self.json({"ok": add_sub(body, me and me["name"])})
        if route == "/api/alerts/test":
            return self.json(send_test(self.team(me)))
        if route == "/api/brief/seen":                            # Today's brief: Got it, kept per person per team
            return self.json(brief_seen_save(self.team(me), me and me["name"], body))
        if route == "/api/alerts/prefs":                          # Settings > Alerts switches
            team = self.team(me)
            if me and not AUTHM.is_operator(me) and team is None:
                return self.json(dict(alert_prefs(team), ok=False, error="Only the team's owner can change its alerts."), 403)
            st = read_json(tdir(team) / ALERT_PREFS, {}) or {}
            if "promo" in body:
                st["promo"] = bool(body.get("promo"))
            if body.get("pre") is not None:                          # "2 hrs before games"
                try:
                    pre = int(body.get("pre"))
                except (TypeError, ValueError):
                    pre = None
                if pre not in BRIEF_PRE:
                    return self.json(dict(alert_prefs(team), ok=False, error="Pick one of the listed times."), 400)
                st["pre"] = pre
            elif "hour" in body:                                     # a set time: 9 AM, 11 AM or Custom (quarter hours)
                try:
                    hr, mn = int(body.get("hour")), int(body.get("min") or 0)
                except (TypeError, ValueError):
                    hr, mn = None, None
                if not (isinstance(hr, int) and BRIEF_FIRST <= hr <= BRIEF_LAST and mn in BRIEF_MINS):
                    return self.json(dict(alert_prefs(team), ok=False, error="Pick a time between 6 AM and 5:45 PM."), 400)
                st.update(hour=hr, min=mn)
                st.pop("pre", None)
            if body.get("lvl") in LEVELS:                         # the phone's help level, so pushes match it
                st["lvl"] = body["lvl"]
            d = tdir(team)
            d.mkdir(parents=True, exist_ok=True)
            write_atomic(d / ALERT_PREFS, json.dumps(st))
            return self.json(dict(alert_prefs(team), ok=True))
        keep = body.get("keep")
        keep = None if keep in (None, "") else str(keep)[:300]
        self.json(request_refresh(str(body.get("reason") or "")[:40], keep, bool(body.get("force")),
                                  self.team(me)))

    def do_GET(self):
        path = unquote(urlparse(self.path).path)
        if path == "/health":                       # outside uptime check (Better Stack): up or not, nothing else
            ua = (self.headers.get("User-Agent") or "").lower()
            if "better" in ua or "uptime" in ua:      # Better Stack's checker; Railway's own healthcheck doesn't count
                UPTIME_HIT["last_at"] = time.time()
            age = data_age_min()
            if loop_stalled():
                return self.json({"ok": False, "age_min": None if age is None else round(age),
                                  "error": "update loop stalled"}, 503)
            return self.json({"ok": True, "age_min": None if age is None else round(age)})
        if path in ("/record", "/api/record"):      # Ryft's public track record: open to anyone, no sign-in
            import trackrecord as TR
            try:
                S = public_record()
            except Exception as e:
                log(f"public track record failed: {type(e).__name__}: {e}")
                S = TR.merge([])
            if path == "/api/record":
                return self.json(S)
            return self.send(200, TR.page(S).encode(), "text/html; charset=utf-8", {"Cache-Control": "no-cache"})
        if path == "/privacy":                      # privacy policy (privacy.py): public, App Store Connect links it
            import privacy
            return self.send(200, privacy.page().encode(), "text/html; charset=utf-8", {"Cache-Control": "no-cache"})
        if path == "/connect/espn":                 # Connect ESPN (espn_link.py): works signed out with a connect token
            return self.send(200, ELM.CONNECT_PAGE.encode(), "text/html; charset=utf-8", {"Cache-Control": "no-store"})
        if path in ("/api/connect/espn", "/api/connect/espn/teams"):
            return self.connect_get(path)
        if path == "/handoff":                      # the iPhone app's sign-in browser: one-time code -> cookie -> page
            q = parse_qs(urlparse(self.path).query)
            nxt = q.get("next", [""])[0]
            tok = AU.redeem(q.get("c", [""])[0]) if nxt in HANDOFF_PAGES else None
            if not tok:
                return self.send(200, plain_page("That link expired", "Go back to Ryft and try again.", glyph="warn",
                                                 tint="orange"), "text/html; charset=utf-8", {"Cache-Control": "no-store"})
            self.send_response(303)
            self.security_headers()
            for k, v in (("Location", nxt), ("Cache-Control", "no-store"), ("Content-Length", "0"),
                         ("Set-Cookie", AUTHM.cookie_header(tok, self.https())),
                         ("Set-Cookie", f"{APP_COOKIE}=1; Max-Age=1800; Path=/; SameSite=Lax"
                                        + ("; Secure" if self.https() else ""))):
                self.send_header(k, v)
            self.end_headers()
            return
        if path == "/" and f"{APP_COOKIE}=1" in (self.headers.get("Cookie") or ""):
            # inside the app's sign-in browser every "Back to the App" lands here: hand control back to the app
            return self.send(303, b"", "text/plain", {"Location": APP_RETURN, "Cache-Control": "no-store"})
        if path in ("/login", "/join"):             # /join?code=...: an invite link opens straight on "Join"
            return self.send(200, AUTHM.LOGIN_PAGE.encode(), "text/html; charset=utf-8", {"Cache-Control": "no-store"})
        if path in ("/connect/yahoo", "/connect/yahoo/callback"):
            return self.yahoo_get(path)
        if path == "/api/me":
            me = self.user()
            u = me and {"name": me["name"], "first": me.get("first") or "", "role": me["role"], "operator": me["operator"], "team": me.get("team"),
                        "teams": my_teams(me)}
            if u and AUTHM.is_operator(me):
                u["friends"] = sorted(AU.teams())            # teams that already have an account (Refer a friend)
                u["signups"] = signups()                     # Settings > Friends > Open sign-ups
            if u:
                u["espn"] = EL.info(me["name"])              # Connect ESPN: linked or not, and since when
                bs = brief_seen(self.team(me), me["name"])
                if bs:
                    u["brief"] = bs                          # what Got it hid today (Today's brief, every device)
            return self.json({"user": u,
                              "auth": AUTH_ON,
                              "espn": ESPN_WRITES, "owner": AU.has_owner(), "connect": connect_options(),
                              "signup": signups()["open"]})
        if path.startswith("/admin/"):
            me = self.user()
            if not me or not AUTHM.is_operator(me):
                return self.send(404, b"Not found", "text/plain")
            if path == "/admin/invite":
                return self.send(200, invite_page(), "text/html; charset=utf-8", {"Cache-Control": "no-store"})
            if path == "/admin/control":                           # Ryft Control: the owner's status page
                import control as CTL
                return self.send(200, CTL.page(control_facts()).encode(), "text/html; charset=utf-8",
                                 {"Cache-Control": "no-store"})
            if path == "/admin/accuracy.csv":                      # projection tracker, every player-game, for a sheet
                import accuracy as AC
                return self.send(200, AC.csv_text(DATA / "accuracy").encode(), "text/csv; charset=utf-8",
                                 {"Cache-Control": "no-store",
                                  "Content-Disposition": "attachment; filename=projection-tracker.csv"})
            text = owner_page(path[len("/admin/"):])
            if text is None:
                return self.send(404, b"Not found", "text/plain")
            return self.send(200, text.encode(), "text/plain; charset=utf-8", {"Cache-Control": "no-store"})
        if AUTH_ON and not is_open(path) and not self.user():
            if path.startswith("/api/") or not (path.endswith("/") or path.endswith(".html")):
                return self.json({"error": "sign in"}, 401)
            return self.send(303, b"", "text/plain", {"Location": "/login", "Cache-Control": "no-store"})
        me = self.user()
        if me and me.get("no_team"):                      # open sign-up, no team yet: only the "Add your team" page
            if path.startswith("/api/") or path == "/data.json":     # (the iPhone app opens Add your team on this)
                return self.json({"error": "Add your team first.", "onboard": True}, 403)
            if path == "/" or path.endswith(".html"):
                return self.send(200, onboard_page(connect_options()), "text/html; charset=utf-8", {"Cache-Control": "no-store"})
            if not is_open(path):                         # the app icon, manifest and service worker still load (the
                return self.send(404, b"Not found", "text/plain")    # icon on this page was a broken image, 2026-12-18)
            me = None                                     # ...from the public copy every signed-out visitor gets
        team = self.team(me)
        if path == "/api/autopilot":
            return self.json(autopilot_info(self.user(), team))
        if path == "/api/users":                          # owner: friends' accounts (Settings > Friends)
            me = self.user()
            if not me or not AUTHM.is_operator(me):
                return self.json({"error": "owner only"}, 403)
            phones = {}
            for x in load_subs():
                if x.get("user"):
                    phones[x["user"]] = phones.get(x["user"], 0) + 1
            return self.json({"users": [dict(m, phones=phones.get(m["name"], 0)) for m in AU.members()],
                              "feedback": (read_json(DATA / FEEDBACK, []) or [])[-30:][::-1]})
        if path == "/api/status":
            return self.json(status(team))
        if path == "/api/push":
            return self.json({"key": vapid()["public"]})
        if path == "/api/alerts":
            return self.json(alerts_info(team))
        if path == "/api/alerts/prefs":
            return self.json(dict(alert_prefs(team), daily=daily_status(team)))
        if path == "/api/live":                                    # Settings > Live Activity
            return self.json(LIVEACT.status(me and me["name"]))
        if path == "/api/gamelog":
            q = parse_qs(urlparse(self.path).query)
            return self.json(*gamelog_api(q.get("ids", [""])[0], q.get("full", [""])[0] == "1"))
        if path.startswith("/api/"):
            return self.json({"error": "not found"}, 404)
        root = live_dir(team)
        if not root:
            if isinstance(team, str) and "again=1" in (urlparse(self.path).query or "") \
                    and ST["team_why"].get(team) == FIRST_FAIL_WHY:
                with LOCK:                        # Try again after a failed first build: show the wait page again
                    ST["team_why"].pop(team, None)
            if team is not None:                  # a friend's first visit: build their team now
                request_refresh("first-visit", None, True, team)
            why = isinstance(team, str) and ST["team_why"].get(team)
            if why and (path == "/" or path.endswith(".html")):
                return self.send(200, cant_read_page(why, my_teams(self.user())), "text/html; charset=utf-8", {"Cache-Control": "no-store"})
            if why and path == "/data.json":              # the iPhone app's loader says it in the app (site_builder)
                return self.json({"why": why[:1].upper() + why[1:] + ".", "retry": why == FIRST_FAIL_WHY}, 409)
            return self.send(503, wait_page(), "text/html; charset=utf-8", {"Cache-Control": "no-store", "Retry-After": "10"})
        rel = path.lstrip("/") or "index.html"
        if rel.endswith("/"):
            rel += "index.html"
        f = (root / rel).resolve()
        if root not in f.parents or not f.is_file():
            return self.send(404, b"Not found", "text/plain")
        ext = f.suffix.lower()
        ctype = {".webmanifest": "application/manifest+json", ".js": "text/javascript"}.get(ext) \
            or mimetypes.guess_type(f.name)[0] or "application/octet-stream"
        if ext in (".html", ".css", ".json"):
            ctype += "; charset=utf-8"
        immutable = f.name.startswith("app.") or ext == ".png"
        h = {"Cache-Control": "public, max-age=31536000, immutable" if immutable else "no-cache"}
        st = f.stat()
        gz_ok = ext in TEXT and "gzip" in (self.headers.get("Accept-Encoding") or "") and st.st_size > 1024
        etag = f'"{st.st_mtime_ns:x}-{st.st_size:x}{"-gz" if gz_ok else ""}"'
        h["ETag"] = etag
        if gz_ok:
            h["Vary"] = "Accept-Encoding"
        if etag in (self.headers.get("If-None-Match") or ""):    # unchanged since last time: no body to send
            self.send_response(304)
            self.security_headers()
            for k, v in h.items():
                self.send_header(k, v)
            self.end_headers()
            return
        body = f.read_bytes()
        if gz_ok:
            key = (str(f), st.st_mtime_ns, len(body))
            if key not in GZ:
                GZ[key] = gzip.compress(body, 6)
            body, h["Content-Encoding"] = GZ[key], "gzip"
        self.send(200, body, ctype, h)


def main():
    DATA.mkdir(parents=True, exist_ok=True)
    try:
        import backup as BK
        BK.auto_restore(DATA, log)                # a brand-new empty volume gets last night's backup first
    except Exception as e:
        log(f"restore check failed: {type(e).__name__}: {e}")
    seed_state()
    try:
        n, m = AU.migrate(), migrate_team_dirs()
        if n or m:
            log(f"accounts moved to the new shape: {n}; team folders renamed: {m}")
    except Exception as e:
        log(f"account / team folder update FAILED: {e}")
    try:
        owner = AU.ensure_owner(os.environ.get("OWNER_USER", ""), os.environ.get("OWNER_PASSWORD", ""))
        if owner:
            log(f"owner account ready: {owner}")
    except Exception as e:
        log(f"owner account NOT set up: {e}")
    if AUTH_ON and not AU.has_owner():
        log("AUTH=1 but there is no owner account yet: set OWNER_USER and OWNER_PASSWORD (nobody can sign in)")
    log(f"sign-in {'REQUIRED (AUTH=1)' if AUTH_ON else 'optional (owner pages only)'}")
    shutil.rmtree(DATA / "hotweb", ignore_errors=True)   # this deploy's own web/ is the starting point
    try:
        shell_update("new deploy")                # new app code live before the first visitor, no ESPN build
    except Exception as e:
        log(f"shell update failed: {e}")
    start_worker("hot", hot_loop)
    start_worker("loop", loop)
    start_worker("teams", team_loop)
    start_worker("live", live_loop)
    threading.Thread(target=watchdog_loop, daemon=True, name="watchdog").start()
    log(f"serving on port {PORT}; data in {DATA}; alerts {'on' if SEND_ALERTS else 'OFF'}; "
        f"error reports {'on' if MON.init() else 'off'}")
    Server(("", PORT), Handler).serve_forever()


if __name__ == "__main__":
    main()
