#!/usr/bin/env python3
"""
YAHOO SIGN-IN (READ-ONLY): link a person's Yahoo account so their Yahoo fantasy hockey teams can join their account
(Settings > Your teams > Add a team > Yahoo).

How it works
  - The app is a Yahoo developer app (Railway Variables YAHOO_CLIENT_ID / YAHOO_CLIENT_SECRET; Jack registers it, see
    the "Add Yahoo" thread). Until both are set, Add a team shows Yahoo as "Coming soon".
  - /connect/yahoo sends the signed-in person to Yahoo's sign-in page (OAuth 2.0 authorization code flow). Yahoo sends
    them back to /connect/yahoo/callback with a one-time code; we swap it for an access token (1 hour) and a refresh
    token, saved per account on the volume, encrypted with Connect ESPN's key (DATA_DIR/yahoo_tokens.json). Passwords never
    pass through the app.
  - Then we list their Yahoo NHL teams for the current season, with each league's scoring type. Only head-to-head
    points leagues ("headpoint") can be added: every piece of advice is built on points, so categories ("head"),
    rotisserie and total-points leagues are listed as not supported yet.
  - Read-only: Yahoo only grants this app read access, and nothing here writes to Yahoo.

A linked team is built by platforms/yahoo.py; build_env_for() hands that build a fresh token.
"""
import base64
import json
import os
import secrets
import threading
import time
from pathlib import Path
from urllib.parse import urlencode

import requests

AUTH_URL = "https://api.login.yahoo.com/oauth2/request_auth"
TOKEN_URL = "https://api.login.yahoo.com/oauth2/get_token"
API = "https://fantasysports.yahooapis.com/fantasy/v2"
STATE_MIN = 15                         # a sign-in started this long ago can no longer finish
SUPPORTED = {"headpoint"}              # Yahoo's scoring_type for head-to-head points
SCORING_NAME = {"head": "Categories", "headone": "Categories (one win)", "roto": "Rotisserie", "point": "Total points",
                "headpoint": "Head-to-head points"}

_LOCK = threading.Lock()
_STATES = {}                           # state -> (account, expires)


def configured():
    return bool(os.environ.get("YAHOO_CLIENT_ID") and os.environ.get("YAHOO_CLIENT_SECRET"))


def _dir():
    return Path(os.environ.get("DATA_DIR") or "/data")


def _store():
    return _dir() / "yahoo_tokens.json"


def _fernet():
    """The same key Connect ESPN encrypts logins with (CREDS_KEY, or DATA_DIR/creds.key)."""
    import espn_link
    return espn_link.Links(_dir()).fernet()


def _read():
    try:
        raw = _store().read_bytes()
    except OSError:
        return {}
    try:
        return json.loads(_fernet().decrypt(raw))
    except Exception:
        return {}


def _write(d):
    p = _store()
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "wb") as f:
        f.write(_fernet().encrypt(json.dumps(d).encode()))
    os.replace(tmp, p)


def linked(name):
    return name in _read()


def forget(name):
    with _LOCK:
        d = _read()
        if d.pop(name, None) is not None:
            _write(d)


# ---------------------------------------------------------------- sign-in
def start_url(name, redirect_uri):
    """Where to send a signed-in account to sign in with Yahoo."""
    st = secrets.token_urlsafe(24)
    with _LOCK:
        now = time.time()
        for k in [k for k, v in _STATES.items() if v[1] < now]:
            _STATES.pop(k, None)
        _STATES[st] = (name, now + STATE_MIN * 60)
    return AUTH_URL + "?" + urlencode({"client_id": os.environ["YAHOO_CLIENT_ID"], "redirect_uri": redirect_uri,
                                       "response_type": "code", "state": st})


def _basic():
    raw = f"{os.environ['YAHOO_CLIENT_ID']}:{os.environ['YAHOO_CLIENT_SECRET']}".encode()
    return {"Authorization": "Basic " + base64.b64encode(raw).decode()}


def _token(form):
    r = requests.post(TOKEN_URL, data=form, headers=_basic(), timeout=20)
    if r.status_code != 200:
        raise ValueError(f"Yahoo said no ({r.status_code})")
    j = r.json()
    return {"access": j["access_token"], "refresh": j.get("refresh_token"),
            "exp": time.time() + int(j.get("expires_in") or 3600) - 120}


def finish(name, state, code, redirect_uri):
    """Swap Yahoo's one-time code for tokens and save them. Raises ValueError with a plain reason."""
    with _LOCK:
        who = _STATES.pop(state or "", None)
    if not who or who[1] < time.time() or who[0] != name:
        raise ValueError("That Yahoo sign-in expired or was started on another account. Try again")
    tok = _token({"grant_type": "authorization_code", "code": code, "redirect_uri": redirect_uri})
    with _LOCK:
        d = _read()
        d[name] = dict(tok, at=int(time.time()))
        _write(d)


def access_token(name):
    """A working access token for this account (refreshed when it's about to run out), or None if not linked."""
    with _LOCK:
        t = _read().get(name)
    if not t:
        return None
    if t.get("exp", 0) > time.time():
        return t["access"]
    new = _token({"grant_type": "refresh_token", "refresh_token": t.get("refresh") or "",
                  "redirect_uri": "oob"})
    new["refresh"] = new.get("refresh") or t.get("refresh")
    with _LOCK:
        d = _read()
        d[name] = dict(t, **new)
        _write(d)
    return new["access"]


def get(name, path):
    tok = access_token(name)
    if not tok:
        raise ValueError("Yahoo isn't linked")
    r = requests.get(f"{API}/{path}", params={"format": "json"}, headers={"Authorization": f"Bearer {tok}"},
                     timeout=30)
    if r.status_code in (401, 403):
        raise ValueError("Yahoo turned the sign-in down. Connect Yahoo again")
    r.raise_for_status()
    return r.json()


# ---------------------------------------------------------------- Yahoo's JSON
def flat(x):
    """Yahoo wraps records as lists of one-key dicts ([{"team_key": ..}, {"name": ..}, [..]]) and collections as
    {"0": {...}, "1": {...}, "count": 2}. Merge a record's pieces into one dict."""
    out = {}
    if isinstance(x, list):
        for part in x:
            if isinstance(part, dict):
                out.update(part)
            elif isinstance(part, list):
                out.update(flat(part))
    elif isinstance(x, dict):
        out.update(x)
    return out


def items(coll, key):
    """The records of a Yahoo collection ({"0": {key: ...}, "count": n}) in order."""
    if not isinstance(coll, dict):
        return []
    return [coll[k][key] for k in sorted((k for k in coll if k.isdigit()), key=int)
            if isinstance(coll[k], dict) and key in coll[k]]


def teams_from(users_json):
    """[(team_key, team name, game season)] from users;use_login=1/games;game_codes=nhl/teams."""
    out = []
    users = (users_json.get("fantasy_content") or {}).get("users") or {}
    for u in items(users, "user"):
        u = u if isinstance(u, list) else [u]
        games = next((p["games"] for p in u if isinstance(p, dict) and "games" in p), {})
        for g in items(games, "game"):
            g = g if isinstance(g, list) else [g]
            gi = flat(g[0] if g else {})
            tcoll = next((p["teams"] for p in g[1:] if isinstance(p, dict) and "teams" in p), {})
            for t in items(tcoll, "team"):
                ti = flat(t[0] if isinstance(t, list) and t else t)
                if ti.get("team_key"):
                    out.append((ti["team_key"], str(ti.get("name") or "Yahoo team"), str(gi.get("season") or "")))
    return out


def league_info(settings_json):
    """{name, season, scoring_type} from league/<key>/settings."""
    lg = (settings_json.get("fantasy_content") or {}).get("league") or []
    info = flat(lg[0] if isinstance(lg, list) and lg else lg)
    st = {}
    for p in (lg[1:] if isinstance(lg, list) else []):
        if isinstance(p, dict) and "settings" in p:
            st = flat(p["settings"])
    return {"name": str(info.get("name") or "Yahoo league"), "season": str(info.get("season") or ""),
            "scoring_type": str(st.get("scoring_type") or info.get("scoring_type") or "")}


def my_teams(name):
    """The account's Yahoo hockey teams for the newest season they play: [{ref fields..., supported, why}].
    ref fields: platform "yahoo", league (league key like 465.l.12345), season, team (team number), name,
    league_name."""
    teams = teams_from(get(name, "users;use_login=1/games;game_codes=nhl/teams"))
    if not teams:
        return []
    newest = max(s for _, _, s in teams)
    out, seen = [], {}
    for tkey, tname, season in teams:
        if season != newest or ".t." not in tkey:
            continue
        lkey, num = tkey.rsplit(".t.", 1)
        if lkey not in seen:
            try:
                seen[lkey] = league_info(get(name, f"league/{lkey}/settings"))
            except Exception as e:                   # one league that can't be read never hides the others
                seen[lkey] = {"name": "Yahoo league", "season": season, "scoring_type": "", "err": str(e)}
        li = seen[lkey]
        ok = li["scoring_type"] in SUPPORTED
        why = None if ok else ("Couldn't read this league's settings" if li.get("err") else
                               f"{SCORING_NAME.get(li['scoring_type'], li['scoring_type'] or 'This')} league: "
                               "only head-to-head points leagues are supported for now")
        out.append({"platform": "yahoo", "league": lkey, "season": li["season"] or season, "team": num,
                    "name": tname, "league_name": li["name"], "supported": ok, "why": why})
    return out


def build_env_for(name):
    """What a build needs to read this person's Yahoo team (platforms/yahoo.py), or (None, why): a fresh access token
    (good for an hour, longer than a build) and the ESPN league to read player stats through (the operator's own,
    LEAGUE_ID in the server's settings; read-only, re-scored in the Yahoo league's points)."""
    if not linked(name):
        return None, "Yahoo isn't linked on this account (Add a team, Yahoo)"
    try:
        tok = access_token(name)
    except Exception as e:
        return None, f"Yahoo sign-in couldn't be refreshed ({type(e).__name__}). Connect Yahoo again"
    if not tok:
        return None, "Yahoo isn't linked on this account (Add a team, Yahoo)"
    pool = os.environ.get("ESPN_POOL_LEAGUE") or os.environ.get("LEAGUE_ID") or ""
    if not pool:
        return None, "no ESPN league to read player stats from (set LEAGUE_ID)"
    return {"YAHOO_TOKEN": tok, "ESPN_POOL_LEAGUE": pool}, ""
