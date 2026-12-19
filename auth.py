#!/usr/bin/env python3
"""
ACCOUNTS AND SIGN-IN for the always-on server (server.py). Nothing here talks to ESPN.

How it works
  - Accounts live on the volume (DATA_DIR/users.json): a name, the operator flag, the person's teams and a
    scrypt password hash (shape below).
    Passwords are never stored or logged.
  - The owner account comes from Railway Variables OWNER_USER and OWNER_PASSWORD (created on boot, password updated if
    the variable changes). Members join with a one-time invite code the owner makes (POST /api/invite).
  - Signing in sets one cookie (fh_s): a random 256-bit token, HttpOnly, Secure, SameSite=Lax, good for 180 days and
    renewed while in use, so the home-screen app stays signed in. Only a SHA-256 of each token is stored
    (DATA_DIR/sessions.json), so a copy of the volume can't be used to sign in.
  - Wrong passwords are rate limited per address and per account (MAX_FAILS in FAIL_WINDOW).
  - The server only REQUIRES sign-in when AUTH=1 (Railway Variables). Until then the app works exactly as before, and
    signing in is only needed for the owner's private pages (/admin/backtest, /admin/lifetime).

Who an account is (2026-12-10, so the app can go public later without a rewrite):
  {"pw", "created", "seen", "operator": bool, "teams": [{"platform", "league", "season", "team"}]}
  - operator: runs the whole app (invites, Settings > Friends, /admin pages, ESPN writes). Separate from any league:
    today it is the owner account from OWNER_USER, but it is never "the league owner".
  - teams: every fantasy team the person has, in any league. Today a friend has one team in the operator's league and
    the operator's own team is the server's LEAGUE_ID / TEAM_ID. Accounts saved in the old shape ({"role", "league":
    {"team_id"}}) are read as the new one and rewritten on boot (Auth.migrate).

Friends in the owner's league: an invite can name a team (POST /api/invite {"team": 5}). The account it makes is tied
to that team (league.team_id) and the server builds and serves that team's own app (server.queue_teams, team_loop). An account
with no team sees the owner's team, as before. Last use is remembered per account (at most one write an hour), so the
server only keeps building teams somebody is using.
"""
import hashlib
import hmac
import json
import os
import re
import secrets
import threading
import time
from pathlib import Path

COOKIE = "fh_s"
SESSION_DAYS = 180
RENEW_DAYS = 7                     # renew a session's expiry at most once a week (fewer writes)
HANDOFF_SECS = 120                  # iPhone app -> a server page (Yahoo sign-in): one-time code lifetime
INVITE_DAYS = 7
RESET_HOURS = 48                    # a password reset link works this long, once
MAX_FAILS = 8                      # wrong passwords allowed per address and per account...
FAIL_WINDOW = 15 * 60              # ...in this many seconds
SCRYPT = {"n": 2 ** 14, "r": 8, "p": 1}
NAME_RE = re.compile(r"^[a-z0-9][a-z0-9_.-]{2,31}$")
# New accounts sign in with their email (user, 2026-12-18: "will we have them put in their first and last name in addition
# to a username? Because now that is a username."): the email is the account's key, the first name is what Ryft calls them.
# Accounts made before keep their username, and either one signs in.
EMAIL_RE = re.compile(r"^[a-z0-9._%+'-]{1,64}@[a-z0-9-]+(\.[a-z0-9-]+)*\.[a-z]{2,24}$")
FIRST_RE = re.compile(r"^[^\W\d_][^\W\d_ .'-]*(?:[ .'-][^\W\d_]+)*$")
MIN_PW, MAX_PW = 8, 200
SEEN_EVERY = 3600                  # write an account's last use at most once an hour
OPEN_PER_IP = 3                    # open sign-ups (no invite) allowed per address in FAIL_WINDOW


def _b(x):
    return x.hex()


def hash_password(pw, salt=None):
    salt = salt or secrets.token_bytes(16)
    h = hashlib.scrypt(pw.encode("utf-8"), salt=salt, dklen=32, **SCRYPT)
    return f"scrypt${SCRYPT['n']}${SCRYPT['r']}${SCRYPT['p']}${_b(salt)}${_b(h)}"


def check_password(pw, stored):
    try:
        kind, n, r, p, salt, h = stored.split("$")
        if kind != "scrypt":
            return False
        got = hashlib.scrypt(pw.encode("utf-8"), salt=bytes.fromhex(salt), dklen=32, n=int(n), r=int(r), p=int(p))
        return hmac.compare_digest(got.hex(), h)
    except Exception:
        return False


def _tok_hash(tok):
    return hashlib.sha256(tok.encode("utf-8")).hexdigest()


def norm_name(name):
    return str(name or "").strip().lower()


def clean_first(first):
    """A first name as typed, tidied ("  mike " -> "Mike"), or "" when it isn't a name."""
    f = re.sub(r"\s+", " ", str(first or "")).strip()[:30]
    if not f or not FIRST_RE.match(f):
        return ""
    return f[:1].upper() + f[1:]


def is_operator(u):
    """Runs the app (not a league role). Old accounts said role "owner"."""
    return bool(u) and bool(u.get("operator") if "operator" in u else u.get("role") == "owner")


def is_open_signup(u):
    """Joined without an invite (open sign-up): sees only teams its own login connects, never the operator's."""
    return bool(u) and bool(u.get("open")) and not is_operator(u)


def no_team(u):
    """An open sign-up that hasn't connected a team yet: it sees the "Add your team" page and nothing else."""
    return is_open_signup(u) and not teams_of(u)


def teams_of(u, home=None):
    """An account's teams as [{"platform", "league", "season", "team"}], old shape included. home fills in the league
    and season an old account's team was in (always the operator's league)."""
    if not u:
        return []
    if isinstance(u.get("teams"), list):
        return [t for t in u["teams"] if isinstance(t, dict) and str(t.get("team", "")).isdigit()]
    lg, home = u.get("league") or {}, home or {}
    t = str(lg.get("team_id") or "")
    if not t.isdigit():
        return []
    return [{"platform": str(lg.get("platform") or home.get("platform") or "espn"),
             "league": str(lg.get("league_id") or home.get("league") or ""),
             "season": str(lg.get("season") or home.get("season") or ""), "team": t}]


REF_FIELDS = ("platform", "league", "season", "team", "name", "league_name", "public")   # public: read with no login


def ref_key(t):
    """One team's id across every platform and league: 'espn:557638258:5'."""
    return f"{t.get('platform') or 'espn'}:{t.get('league') or ''}:{t.get('team')}"


def active_ref(u, home=None):
    """The team an account is looking at: the one it picked last (Settings > Your teams), else its first team, else
    None (an account with no team sees the operator's team)."""
    ts = teams_of(u, home)
    want = (u or {}).get("active")
    for t in ts:
        if ref_key(t) == want:
            return t
    return ts[0] if ts else None


def team_of(u, league=None):
    """The friend's team an account sees (an int) in this league (None = any; a team with no league counts as the
    operator's), or None: the operator, and members with no team, see the operator's team. An account that picked a
    team in this league sees that one."""
    if not u or is_operator(u):
        return None
    ts = [t for t in teams_of(u) if league is None or not t.get("league") or str(t["league"]) == str(league)]
    act = active_ref(u)
    for t in ([act] if act in ts else []) + ts:
        return int(t["team"])
    return None


class Auth:
    def __init__(self, data_dir, now=time.time, home=None):
        self.dir = Path(data_dir)
        # the operator's league: {"platform", "league", "season"} (server settings); friends' teams are in it
        self.home = {k: str(v) for k, v in (home or {}).items()}
        self.now = now
        self.lock = threading.Lock()
        self.fails = {}                       # key -> [timestamps]
        self._seen = {}                       # account -> last time its last use was written down
        # a password check is slow on purpose; this dummy hash keeps "no such user" just as slow
        self._dummy = hash_password(secrets.token_hex(8))

    # ------------------------------------------------------------ storage
    def _read(self, name, default):
        try:
            return json.loads((self.dir / name).read_text(encoding="utf-8"))
        except Exception:
            return default

    def _write(self, name, obj):
        self.dir.mkdir(parents=True, exist_ok=True)
        p = self.dir / name
        tmp = p.with_suffix(p.suffix + ".tmp")
        tmp.write_text(json.dumps(obj, indent=1, sort_keys=True), encoding="utf-8")
        try:
            os.chmod(tmp, 0o600)
        except OSError:
            pass
        os.replace(tmp, p)

    def users(self):
        return self._read("users.json", {})

    def has_owner(self):
        return any(is_operator(u) for u in self.users().values())

    def team_ref(self, team):
        """A team in the operator's league, in the account shape."""
        return {"platform": self.home.get("platform", "espn"), "league": self.home.get("league", ""),
                "season": self.home.get("season", ""), "team": str(int(team))}

    def _own(self, operator):
        """The operator's own team (server TEAM_ID) for an operator account with none listed."""
        return [self.team_ref(self.home["team"])] if operator and str(self.home.get("team", "")).isdigit() else []

    def migrate(self):
        """Rewrite accounts saved in the old shape (role + league.team_id) in the new one. Safe to run every boot."""
        with self.lock:
            us = self.users()
            n = 0
            for u in us.values():
                if "operator" in u and isinstance(u.get("teams"), list) and "role" not in u and "league" not in u:
                    continue
                u["operator"] = is_operator(u)
                u["teams"] = teams_of(u, self.home) or self._own(u["operator"])
                u.pop("role", None)
                u.pop("league", None)
                n += 1
            if n:
                self._write("users.json", us)
        return n

    # ------------------------------------------------------------ accounts
    def add_user(self, name, pw, operator=False, teams=None, open_=False, first=None):
        name = norm_name(name)
        mail = "@" in name
        if mail and not (len(name) <= 120 and EMAIL_RE.match(name)):
            raise ValueError("That email doesn’t look right.")
        if not mail and not NAME_RE.match(name):
            raise ValueError("Names are 3 to 32 letters, numbers, dots, dashes or underscores.")
        first = clean_first(first)
        if mail and not first:
            raise ValueError("Add your first name.")
        if not (MIN_PW <= len(pw or "") <= MAX_PW):
            raise ValueError(f"Passwords need at least {MIN_PW} characters.")
        with self.lock:
            us = self.users()
            if name in us:
                raise ValueError("That email already has an account. Sign in instead." if mail else "That name is taken.")
            us[name] = {"operator": bool(operator), "pw": hash_password(pw), "created": int(self.now()),
                        "teams": list(teams or [])}
            if first:
                us[name]["first"] = first
            if mail:
                us[name]["email"] = name
            if open_:
                us[name]["open"] = True
            self._write("users.json", us)
        return name

    def ensure_owner(self, name, pw):
        """The owner account from OWNER_USER / OWNER_PASSWORD: made if missing, password updated if it changed."""
        name = norm_name(name)
        if not name or not pw:
            return None
        with self.lock:
            us = self.users()
            u = us.get(name)
            if u and is_operator(u) and check_password(pw, u.get("pw", "")):
                return name
        if u is None:
            return self.add_user(name, pw, operator=True, teams=self._own(True))
        if len(pw) < MIN_PW:
            raise ValueError(f"OWNER_PASSWORD needs at least {MIN_PW} characters.")
        with self.lock:
            us = self.users()
            us[name]["teams"] = teams_of(us[name], self.home) or self._own(True)
            us[name].pop("role", None)
            us[name].pop("league", None)
            us[name].update(operator=True, pw=hash_password(pw))
            self._write("users.json", us)
            self._drop_sessions(name)             # a new password signs every device out
        return name

    # ------------------------------------------------------------ rate limit
    def _limited(self, *keys, most=MAX_FAILS):
        t = self.now()
        for k in keys:
            self.fails[k] = [x for x in self.fails.get(k, []) if t - x < FAIL_WINDOW]
            if len(self.fails[k]) >= most:
                return True
        return False

    def _fail(self, *keys):
        t = self.now()
        if len(self.fails) > 5000:                # many addresses: forget the ones with nothing recent
            self.fails = {k: v for k, v in self.fails.items() if v and t - v[-1] < FAIL_WINDOW}
        for k in keys:
            self.fails.setdefault(k, []).append(t)

    # ------------------------------------------------------------ sessions
    def login(self, name, pw, ip="?"):
        """(token, None) or (None, reason). reason is 'bad' or 'slow down'."""
        name = norm_name(name)
        keys = ("ip:" + str(ip), "user:" + name)
        if self._limited(*keys):
            return None, "slow down"
        u = self.users().get(name)
        ok = check_password(pw or "", u["pw"] if u else self._dummy)
        if not (u and ok):
            self._fail(*keys)
            return None, "bad"
        return self._new_session(name), None

    def _new_session(self, name):
        tok = secrets.token_urlsafe(32)
        with self.lock:
            ss = self._read("sessions.json", {})
            t = self.now()
            ss = {k: v for k, v in ss.items() if v.get("exp", 0) > t}
            ss[_tok_hash(tok)] = {"user": name, "exp": int(t + SESSION_DAYS * 86400), "made": int(t)}
            self._write("sessions.json", ss)
        return tok

    # ------------------------------------------------------------ iPhone app: hand a sign-in to a web page
    # The iPhone app signs in with a token it keeps (no cookies), so a page that has to run on the server itself (Yahoo's
    # sign-in) opens with a one-time code instead: good once, for 2 minutes, and it makes a new session of its own.
    def handoff(self, name):
        code = secrets.token_urlsafe(24)
        with self.lock:
            t = self.now()
            self._handoffs = {k: v for k, v in getattr(self, "_handoffs", {}).items() if v[1] > t}
            self._handoffs[_tok_hash(code)] = (name, t + HANDOFF_SECS)
        return code

    def redeem(self, code):
        """A new session token for a handoff code, or None (unknown, used or expired)."""
        if not code or len(str(code)) > 100:
            return None
        with self.lock:
            row = getattr(self, "_handoffs", {}).pop(_tok_hash(str(code)), None)
        if not row or row[1] <= self.now() or row[0] not in self.users():
            return None
        return self._new_session(row[0])

    def session(self, tok):
        """The signed-in account {'name', 'operator', 'role', 'teams', 'team'} for a cookie token, or None. role ("owner"
        for the operator, else "member") is kept for the app's Settings sheet."""
        if not tok or len(tok) > 100:
            return None
        h = _tok_hash(tok)
        ss = self._read("sessions.json", {})
        s = ss.get(h)
        t = self.now()
        if not s or s.get("exp", 0) <= t:
            return None
        u = self.users().get(s["user"])
        if not u:
            return None
        if s["exp"] - t < (SESSION_DAYS - RENEW_DAYS) * 86400:      # in use: push the expiry out again
            with self.lock:
                ss = self._read("sessions.json", {})
                if h in ss:
                    ss[h]["exp"] = int(t + SESSION_DAYS * 86400)
                    self._write("sessions.json", ss)
        if t - self._seen.get(s["user"], 0) >= SEEN_EVERY:
            self._seen[s["user"]] = t
            with self.lock:
                us = self.users()
                if s["user"] in us:
                    us[s["user"]]["seen"] = int(t)
                    self._write("users.json", us)
        return self.view(s["user"], u)

    def view(self, name, u=None):
        """An account as the server sees it (the same shape as session()), or None. For work done without a request,
        like the Live Activity pass, which follows the team the account looks at now."""
        u = u or self.users().get(name)
        if not u:
            return None
        op = is_operator(u)
        act = active_ref(u, self.home)
        return {"name": name, "first": u.get("first") or "", "operator": op, "role": "owner" if op else "member",
                "teams": teams_of(u, self.home), "team": team_of(u, self.home.get("league")),
                "active": act, "active_key": act and ref_key(act), "open": is_open_signup(u), "no_team": no_team(u)}

    # ------------------------------------------------------------ several teams (Settings > Your teams)
    def set_active(self, name, key):
        """Switch the team an account sees (on every phone it's signed in on). False if it isn't one of its teams."""
        with self.lock:
            us = self.users()
            u = us.get(name)
            if not u or key not in {ref_key(t) for t in teams_of(u, self.home)}:
                return False
            u["active"] = key
            self._write("users.json", us)
        return True

    def add_teams(self, name, refs, activate=True):
        """Add teams to an account (deduped on platform + league + team; never removes any). The first new one
        becomes the one it sees. Returns how many were new."""
        with self.lock:
            us = self.users()
            u = us.get(name)
            if not u:
                return 0
            have = teams_of(u, self.home)
            keys = {ref_key(t) for t in have}
            new = []
            for r in refs or []:
                r = {k: str(v) for k, v in dict(r).items() if v is not None and k in REF_FIELDS}
                if str(r.get("team", "")).isdigit() and r.get("league") and ref_key(r) not in keys:
                    r.setdefault("platform", "espn")
                    keys.add(ref_key(r))
                    new.append(r)
            if new:
                u["teams"] = have + new
                if activate:
                    u["active"] = ref_key(new[0])
                self._write("users.json", us)
        return len(new)

    def remove_team(self, name, key):
        """Take a team off an account. An account keeps at least one team, and the operator keeps its own."""
        with self.lock:
            us = self.users()
            u = us.get(name)
            if not u:
                return False
            ts = teams_of(u, self.home)
            own = self._own(is_operator(u))
            keep = [t for t in ts if ref_key(t) != key]
            if len(keep) == len(ts) or not keep or (own and ref_key(own[0]) == key):
                return False
            u["teams"] = keep
            if u.get("active") == key:
                u.pop("active", None)
            self._write("users.json", us)
        return True

    def refs_in_use(self, home_league=None):
        """{ref key: (ref, newest last use, account name)} for every team someone is looking at that is NOT in the
        operator's league (those are built by server.team_loop). The account is whose login reads it."""
        out = {}
        for n, u in self.users().items():
            act = active_ref(u, self.home)
            if not act or not act.get("league") or str(act.get("league")) == str(home_league or self.home.get("league")) \
                    and (act.get("platform") or "espn") == (self.home.get("platform") or "espn"):
                continue
            seen = int(u.get("seen") or u.get("created") or 0)
            k = ref_key(act)
            if k not in out or seen > out[k][1]:
                out[k] = (act, seen, n)
        return out

    def teams(self):
        """{team id: newest last use (seconds, 0 = never)} for every friend's team that has an account."""
        out = {}
        for u in self.users().values():
            t = team_of(u, self.home.get("league"))
            if t is not None:
                out[t] = max(out.get(t, 0), int(u.get("seen") or u.get("created") or 0))
        return out

    def logout(self, tok):
        if not tok:
            return
        with self.lock:
            ss = self._read("sessions.json", {})
            if ss.pop(_tok_hash(tok), None) is not None:
                self._write("sessions.json", ss)

    def members(self):
        """Every account but the owner's: name, team (or None), when it was made and when it was last used."""
        return sorted(({"name": n, "team": team_of(u, self.home.get("league")), "created": int(u.get("created") or 0),
                        "seen": int(u.get("seen") or 0), "open": is_open_signup(u), "first": u.get("first") or "",
                        "reset_ask": int(u.get("reset_ask") or 0),
                        "teams": [str(t.get("name") or f"Team {t['team']}") for t in teams_of(u)] if is_open_signup(u) else []}
                       for n, u in self.users().items() if not is_operator(u)),
                      key=lambda m: m["name"])

    def open_count(self):
        """How many accounts joined through open sign-up (the cap counts these)."""
        return sum(1 for u in self.users().values() if is_open_signup(u))

    def remove(self, name):
        """Delete a member's account and sign out every device it is on. The owner can't be removed this way."""
        name = norm_name(name)
        with self.lock:
            us = self.users()
            if name not in us or is_operator(us[name]):
                return False
            us.pop(name)
            self._write("users.json", us)
            self._drop_sessions(name)
        self._seen.pop(name, None)
        return True

    def _drop_sessions(self, name):
        ss = self._read("sessions.json", {})
        ss = {k: v for k, v in ss.items() if v.get("user") != name}
        self._write("sessions.json", ss)

    # ------------------------------------------------------------ forgot password (2026-12-19)
    # There is no email service yet, so a reset goes through the app's operator: "Forgot password?" on the sign-in page
    # records the ask (and pings the operator's phone); the operator taps Reset password on that friend in
    # Settings > Friends and texts the one-time link it makes; the link opens the sign-in page, which sets a new password.
    def reset_ask(self, name, ip="?"):
        """Record a "Forgot password?" ask. Says nothing about whether the account exists. Returns the account name when
        it does (so the server can ping the operator), else None. Rate-limited per address like sign-ins."""
        key = "reset:" + str(ip)
        if self._limited(key, most=OPEN_PER_IP):
            return None
        self._fail(key)
        name = norm_name(name)
        with self.lock:
            us = self.users()
            if name not in us or is_operator(us[name]):
                return None
            us[name]["reset_ask"] = int(self.now())
            self._write("users.json", us)
        return name

    def reset_code(self, name):
        """The operator makes a one-time reset code for an account (Settings > Friends > Reset password)."""
        name = norm_name(name)
        if name not in self.users() or is_operator(self.users()[name]):
            return None
        code = "-".join(secrets.token_hex(3) for _ in range(3))
        with self.lock:
            rs = {k: v for k, v in self._read("resets.json", {}).items() if v.get("exp", 0) > self.now()}
            rs = {k: v for k, v in rs.items() if v.get("user") != name}       # one live link per account
            rs[_tok_hash(code)] = {"user": name, "exp": int(self.now() + RESET_HOURS * 3600)}
            self._write("resets.json", rs)
        return code

    def reset_valid(self, code):
        """The first name of the account a reset code is for, or None."""
        row = self._read("resets.json", {}).get(_tok_hash(str(code or "").strip().lower()))
        if not row or row.get("exp", 0) <= self.now():
            return None
        u = self.users().get(row["user"])
        return (u.get("first") or "") if u else None

    def reset_use(self, code, pw, ip="?"):
        """(token, None) or (None, message): set the new password, sign out every old session, sign in here."""
        if self._limited("ip:" + str(ip)):
            return None, "Too many tries. Wait a few minutes."
        if not (MIN_PW <= len(pw or "") <= MAX_PW):
            return None, f"Passwords need at least {MIN_PW} characters."
        h = _tok_hash(str(code or "").strip().lower())
        with self.lock:
            rs = self._read("resets.json", {})
            row = rs.pop(h, None)
            ok = bool(row) and row.get("exp", 0) > self.now()
            us = self.users()
            if ok and row["user"] in us:
                us[row["user"]]["pw"] = hash_password(pw)
                us[row["user"]].pop("reset_ask", None)
                self._write("users.json", us)
                self._write("resets.json", rs)
                self._drop_sessions(row["user"])
            else:
                ok = False
        if not ok:
            self._fail("ip:" + str(ip))
            return None, "That reset link has expired. Ask for a new one."
        return self._new_session(row["user"]), None

    # ------------------------------------------------------------ invites
    def invite(self, by, team=None):
        """A one-time code. With a team, the account it makes is tied to that team in the owner's league."""
        code = "-".join(secrets.token_hex(2) for _ in range(3))     # e.g. 4f1a-09bc-77de: easy to read out
        with self.lock:
            inv = {k: v for k, v in self._read("invites.json", {}).items() if v.get("exp", 0) > self.now()}
            inv[_tok_hash(code)] = {"by": by, "exp": int(self.now() + INVITE_DAYS * 86400)}
            if team is not None:
                inv[_tok_hash(code)]["team"] = int(team)
            self._write("invites.json", inv)
        return code

    def signup(self, code, name, pw, ip="?", first=None):
        """(token, None) or (None, message). The invite is used up only when the account is made."""
        if self._limited("ip:" + str(ip)):
            return None, "Too many tries. Wait a few minutes."
        h = _tok_hash(str(code or "").strip().lower())
        with self.lock:                   # take the code before making the account: two sign-ups at once can't both
            inv = self._read("invites.json", {})     # use one invite (security review 2026-12-10)
            row = inv.pop(h, None)
            if row is not None:
                self._write("invites.json", inv)
        if row is None or row.get("exp", 0) <= self.now():
            self._fail("ip:" + str(ip))
            return None, "That invite code isn't valid."
        team = row.get("team")
        try:
            self.add_user(name, pw, teams=[self.team_ref(team)] if team is not None else None, first=first)
        except ValueError as e:                      # name taken, short password: the code still works
            with self.lock:
                inv = self._read("invites.json", {})
                inv[h] = row
                self._write("invites.json", inv)
            return None, str(e)
        return self.login(name, pw, ip)[0], None


    def signup_open(self, name, pw, ip="?", cap=0, first=None):
        """Open sign-up, no invite: (token, None) or (None, message). The account starts with no team and sees only
        the teams its own ESPN or Yahoo login connects. cap = most open accounts allowed (the operator's limit)."""
        key = "signup:" + str(ip)
        if self._limited("ip:" + str(ip)) or self._limited(key, most=OPEN_PER_IP):
            return None, "Too many tries. Wait a few minutes."
        if self.open_count() >= cap:
            return None, "We’re full for now. Try again soon."
        try:
            self.add_user(name, pw, open_=True, first=first)
        except ValueError as e:
            return None, str(e)
        self._fail(key)                              # counts toward this address's sign-ups
        return self.login(name, pw, ip)[0], None


def cookie_header(tok, secure=True, clear=False):
    attrs = ["Path=/", "HttpOnly", "SameSite=Lax"] + (["Secure"] if secure else [])
    if clear:
        return f"{COOKIE}=; Max-Age=0; " + "; ".join(attrs)
    return f"{COOKIE}={tok}; Max-Age={SESSION_DAYS * 86400}; " + "; ".join(attrs)


def token_from(cookie_hdr):
    for part in str(cookie_hdr or "").split(";"):
        k, _, v = part.strip().partition("=")
        if k == COOKIE:
            return v
    return None


# ------------------------------------------------------------ the sign-in page (served by server.py)
# User, 2026-12-16, on the old sign-in (a settings-style Name/Password list under "Sign in / Ryft"): "The sign in looks
# pretty elementary." It is the first thing a new player sees, so it carries the premium Ryft look: an ice-blue glow
# behind the app icon, a RYFT eyebrow in the label face, two separate fields with a symbol and a label that floats up,
# an ice-blue ring on the field you're typing in, a show/hide eye, and a gentle shake on a wrong password. Still iOS:
# SF text, capsule button pinned at the bottom, quiet text button under it, no launch animation that slows sign-in.
LOGIN_PAGE = r"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
<meta name="apple-mobile-web-app-capable" content="yes"><meta name="apple-mobile-web-app-status-bar-style" content="black-translucent">
<meta name="color-scheme" content="light dark"><meta name="apple-mobile-web-app-title" content="Ryft">
<link rel="manifest" href="/manifest.webmanifest"><link rel="apple-touch-icon" href="/apple-touch-icon-v5.png"><title>Ryft</title>
<style>__OBCSS__
:root{--ff:#f2f2f7;--fr:rgba(60,60,67,.12);--glw:rgba(26,120,255,.20);--glw2:rgba(23,178,238,.14)}
@media (prefers-color-scheme:dark){:root{--ff:#141416;--fr:rgba(255,255,255,.08);--glw:rgba(40,120,255,.34);--glw2:rgba(23,178,238,.20)}}
body:before{content:"";position:fixed;inset:0 0 auto;height:62vh;pointer-events:none;z-index:0;
background:radial-gradient(70% 55% at 50% 18%,var(--glw),transparent 72%),radial-gradient(45% 40% at 78% 6%,var(--glw2),transparent 70%)}
body:after{content:"";position:fixed;left:-20%;right:-20%;top:calc(env(safe-area-inset-top) + 150px);height:1px;pointer-events:none;z-index:0;
transform:rotate(-14deg);background:linear-gradient(90deg,transparent,rgba(74,163,255,.0) 20%,rgba(74,163,255,.55) 50%,rgba(34,211,238,.0) 80%,transparent);
filter:blur(.4px);opacity:.7}
main.ob{position:relative;z-index:1;padding-top:calc(env(safe-area-inset-top) + 64px)}
.hero{padding:8px 8px 30px;animation:siIn .7s cubic-bezier(.2,.8,.2,1) both}
.hero .gl{width:92px;height:92px;border-radius:24px;margin-bottom:26px;position:relative}
.hero .gl img{width:92px;height:92px;border-radius:24px}
.hero .gl:after{content:"";position:absolute;inset:0;border-radius:inherit;box-shadow:inset 0 0 0 .5px rgba(255,255,255,.16)}
.hero .ey{font:700 13px/1 -apple-system,system-ui,sans-serif;letter-spacing:.3em;text-indent:.32em;margin:0 0 12px;
background:linear-gradient(120deg,#2f5bff,#1a8cff 52%,#17b2ee);-webkit-background-clip:text;background-clip:text;color:transparent}
.hero h1{font-size:32px;letter-spacing:-.6px;margin-bottom:8px}
.flds{display:flex;flex-direction:column;gap:12px;animation:siIn .7s .06s cubic-bezier(.2,.8,.2,1) both}
.fld{position:relative;display:flex;align-items:center;height:62px;border-radius:18px;background:var(--ff);
box-shadow:inset 0 0 0 1px var(--fr);transition:box-shadow .25s,background-color .25s}
.fld:focus-within{box-shadow:inset 0 0 0 1.5px var(--acc),0 0 0 4px color-mix(in srgb,var(--acc) 16%,transparent)}
.fld>svg{flex:none;width:22px;height:22px;margin:0 12px 0 18px;color:var(--mut);transition:color .25s}
.fld:focus-within>svg{color:var(--acc)}
.fld input{flex:1;min-width:0;height:100%;border:0;background:transparent;color:var(--tx);font:inherit;padding:22px 0 4px;outline:none;border-radius:0}
.fld input:-webkit-autofill{-webkit-box-shadow:0 0 0 40px var(--ff) inset;-webkit-text-fill-color:var(--tx);caret-color:var(--tx)}
.fld label{position:absolute;left:52px;top:50%;transform:translateY(-50%);color:var(--mut);pointer-events:none;transform-origin:0 50%;
transition:transform .22s cubic-bezier(.2,.8,.2,1),color .22s}
.fld input:focus+label,.fld input:not(:placeholder-shown)+label,.fld input:-webkit-autofill+label{transform:translateY(-118%) scale(.74)}
.fld input:focus+label{color:var(--acc)}
.fld .eye{flex:none;width:52px;height:100%;border:0;background:none;color:var(--mut);display:flex;align-items:center;justify-content:center;cursor:pointer;padding:0}
.fld .eye svg{width:22px;height:22px}.fld .eye:active{opacity:.4}.fld .eye .x{display:none}.fld .eye.on .x{display:block}
#su,#fnf{display:none}body.code #su,body.su #fnf{display:flex}
.fgt{display:block;margin:10px 4px 0 auto;padding:6px 2px;border:0;background:none;color:var(--acc);font:inherit;font-size:15px;font-weight:600;cursor:pointer}
.fgt:active{opacity:.4}body.su .fgt,body.fg .fgt,body.rs .fgt{display:none}
body.fg #pwf,body.rs #emf,body.rs #fnf,body.ok #f,body.ok #go{display:none}
.okc{display:none;align-items:center;gap:14px;padding:16px 18px;border-radius:22px;background:var(--ff);font-size:16px;line-height:1.35;animation:siIn .5s cubic-bezier(.2,.8,.2,1) both}
.okc i{flex:none;width:30px;height:30px;border-radius:15px;background:linear-gradient(120deg,#2f5bff,#1a8cff 52%,#17b2ee);position:relative}
.okc i:after{content:"";position:absolute;left:11px;top:6.5px;width:6px;height:12px;border:solid #fff;border-width:0 2.4px 2.4px 0;transform:rotate(45deg)}
body.ok .okc{display:flex}
body.wt .hero,body.wt .flds,body.wt .dock{visibility:hidden}
#hs{display:none}body.hs #hs{display:block}body.hs #f,body.hs .dock.mn,body.hs .hero.mn{display:none}
.hsp{list-style:none;margin:0 0 14px;padding:4px 0;background:var(--ff);border-radius:22px;counter-reset:h;animation:siIn .7s .06s cubic-bezier(.2,.8,.2,1) both}
.hsp li{display:flex;align-items:center;gap:14px;min-height:52px;padding:6px 18px;position:relative;counter-increment:h;font-size:16px}
.hsp li+li:after{content:"";position:absolute;top:0;left:58px;right:0;height:.5px;background:var(--fr)}
.hsp li:before{content:counter(h);flex:none;width:26px;height:26px;border-radius:13px;background:linear-gradient(120deg,#2f5bff,#1a8cff 52%,#17b2ee);color:#fff;font:600 14px/26px -apple-system,system-ui;text-align:center}
.hsp b{font-weight:600}.hsp span{color:var(--mut)}.hsp svg{width:19px;height:19px;color:var(--acc);vertical-align:-3px;margin-left:6px}
.hsc{margin:0 0 12px;padding:14px 18px;border-radius:18px;background:var(--ff);text-align:center;font-size:15px;color:var(--mut)}
.hsc b{display:block;margin-top:4px;color:var(--tx);font:600 22px ui-monospace,SFMono-Regular,monospace;letter-spacing:2px}
.hsw{position:fixed;left:50%;bottom:calc(env(safe-area-inset-bottom) + 6px);transform:translateX(-50%);width:16px;height:16px;color:var(--acc);animation:hsB 1.4s ease-in-out infinite;opacity:.8}
@keyframes hsB{50%{transform:translate(-50%,6px)}}
.flds.bad{animation:siShake .42s cubic-bezier(.36,.07,.19,.97)}
.flds.bad .fld:not(:focus-within){box-shadow:inset 0 0 0 1.5px color-mix(in srgb,var(--bad) 70%,transparent)}
.dock{background:linear-gradient(to bottom,transparent,var(--bg) 18px)}
.btn .ar{display:inline-block;width:18px;height:18px;margin-left:6px;vertical-align:-2px;transition:transform .3s}
.btn:active .ar{transform:translateX(3px)}
@keyframes siIn{from{opacity:0;transform:translateY(10px)}to{opacity:1;transform:none}}
@keyframes siShake{20%,60%{transform:translateX(-7px)}40%,80%{transform:translateX(7px)}}
@media (prefers-reduced-motion:reduce){.hero,.flds,.flds.bad,.hsp,.hsw{animation:none}}
__NAVCSS__</style></head><body class="wt">__NAV__<main class="ob"><div class="ob-body">
<div class="hero mn"><div class="gl" style="background:none;box-shadow:0 18px 44px -14px rgba(26,120,255,.65),0 6px 16px -8px rgba(0,0,0,.5)"><img src="/apple-touch-icon-v5.png" alt=""></div>
<p class="ey">RYFT</p><h1 id="t">Sign in to Ryft</h1><p id="s">Sign in to your account.</p></div>
<form id="f" autocomplete="on" novalidate><div class="flds" id="fl">
<div class="fld" id="su"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M3.5 9.5V7a1.5 1.5 0 0 1 1.5-1.5h14A1.5 1.5 0 0 1 20.5 7v2.5a2.5 2.5 0 0 0 0 5V17a1.5 1.5 0 0 1-1.5 1.5H5A1.5 1.5 0 0 1 3.5 17v-2.5a2.5 2.5 0 0 0 0-5z"/><path d="M14.5 6v2M14.5 11v2M14.5 16v2"/></svg>
<input id="ic" name="code" placeholder=" " autocomplete="one-time-code" autocapitalize="none" spellcheck="false"><label for="ic">Invite code</label></div>
<div class="fld" id="fnf"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="12" cy="8.5" r="3.8"/><path d="M4.5 20c.8-3.6 3.8-5.8 7.5-5.8s6.7 2.2 7.5 5.8"/></svg>
<input id="ifn" name="first" placeholder=" " autocomplete="given-name" autocapitalize="words" spellcheck="false" maxlength="30"><label for="ifn">First name</label></div>
<div class="fld" id="emf"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="3.5" y="5.5" width="17" height="13" rx="2.5"/><path d="M4.5 7l7.5 6 7.5-6"/></svg>
<input id="in" name="name" type="email" inputmode="email" placeholder=" " autocomplete="username" autocapitalize="none" autocorrect="off" spellcheck="false" required><label for="in">Email</label></div>
<div class="fld" id="pwf"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="5" y="10.5" width="14" height="10" rx="2.5"/><path d="M8 10.5V8a4 4 0 0 1 8 0v2.5"/><path d="M12 14.5v2"/></svg>
<input id="ip" name="pw" type="password" placeholder=" " autocomplete="current-password" required><label for="ip">Password</label>
<button class="eye" id="ey" type="button" aria-label="Show password"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M2.5 12S6 5.5 12 5.5 21.5 12 21.5 12 18 18.5 12 18.5 2.5 12 2.5 12z"/><circle cx="12" cy="12" r="3"/><path class="x" d="M4 20L20 4"/></svg></button></div>
</div><button class="fgt" id="fg" type="button">Forgot password?</button><div class="msg" id="m" role="alert"></div>
</form>
<div class="okc" id="okc"><i></i><span id="okt"></span></div>
<div id="hs"><div class="hero"><div class="gl" style="background:none;box-shadow:0 18px 44px -14px rgba(26,120,255,.65),0 6px 16px -8px rgba(0,0,0,.5)"><img src="/apple-touch-icon-v5.png" alt=""></div><p class="ey">RYFT</p><h1>Put Ryft on your Home Screen</h1><p>It opens like an app from there, and that’s where your alerts come. Then make your account in it.</p></div><ol class="hsp"><li><span><b>Share</b><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M12 3v12M8 7l4-4 4 4"/><path d="M8 10H6.5A1.5 1.5 0 0 0 5 11.5v8A1.5 1.5 0 0 0 6.5 21h11a1.5 1.5 0 0 0 1.5-1.5v-8a1.5 1.5 0 0 0-1.5-1.5H16"/></svg> in Safari’s toolbar or ••• menu</span></li><li><b>Add to Home Screen</b></li><li><b>Add</b></li><li><span>Open <b>Ryft</b> from your Home Screen</span></li></ol><div class="hsc" id="hsc" hidden>Your invite code<b id="hsv"></b>You’ll type it in the app.</div></div></div>
<div class="dock mn"><button class="btn" id="go" type="submit" form="f"><span id="gt">Sign In</span><svg class="ar" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M5 12h14M13 6l6 6-6 6"/></svg></button>
<button class="lk" id="sw" type="button">Have an invite code?</button></div>
<div class="dock" id="hsd" style="display:none"><button class="lk" id="hsx" type="button">Continue in Safari instead</button></div><svg class="hsw" id="hsa" style="display:none" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 4v15M6 13l6 6 6-6"/></svg>
</main><script>
(function(){var f=document.getElementById('f'),m=document.getElementById('m'),go=document.getElementById('go'),gt=document.getElementById('gt'),sw=document.getElementById('sw'),
fl=document.getElementById('fl'),ey=document.getElementById('ey'),B=document.body,
t=document.getElementById('t'),s=document.getElementById('s'),Q=new URLSearchParams(location.search),inv=Q.get('code'),md='in',open=false;
var rsc=Q.get('reset'),fg=document.getElementById('fg');
/* "Welcome back" only for someone who has signed in on this device before (user, 2026-12-18: "if its their first time
   opening the app it shouldnt say welcome back. how can we address this to all users?"). Set on every sign-in. */
function seen(){try{return localStorage.getItem('ryft_acct')==='1';}catch(e){return false;}}
var ios=/iPhone|iPad|iPod/.test(navigator.userAgent)||(navigator.platform==='MacIntel'&&navigator.maxTouchPoints>1);
var app=navigator.standalone===true||(window.matchMedia&&matchMedia('(display-mode: standalone)').matches);
var NAT=!!(window.RYFT&&RYFT.native);
function bad(msg){m.textContent=msg;fl.classList.remove('bad');void fl.offsetWidth;fl.classList.add('bad');go.disabled=false;}
fl.addEventListener('animationend',function(e){if(e.animationName==='siShake')fl.classList.remove('bad');});
ey.onclick=function(){var on=f.pw.type==='password';f.pw.type=on?'text':'password';ey.classList.toggle('on',on);
ey.setAttribute('aria-label',on?'Hide password':'Show password');};
/* in: sign in. new: open sign-up. join: an invite link (code filled in). code: type an invite code. */
/* forgot: ask for a reset link (no email service yet: the operator texts it, 2026-12-19). reset: the link's page */
function mode(x,focus){if(x==='forgot'||x==='reset')return pwMode(x,focus);B.classList.remove('fg','rs','ok');go.disabled=false;
md=x;var su=x!=='in';B.classList.toggle('su',su);B.classList.toggle('code',x==='code');m.textContent='';
t.textContent=x==='in'?(seen()?'Welcome back':'Sign in to Ryft'):(x==='new'?'Welcome to Ryft':(x==='join'?'You’re invited':'Join Ryft'));
s.textContent=x==='in'?'Sign in to your account.':(x==='code'?'Enter your invite code, then make your account.'
  :'Your fantasy hockey assistant. Make your account, then connect your league.');
gt.textContent=su?'Create Account':'Sign In';
var il=document.querySelector('label[for=in]');if(il)il.textContent=su?'Email':'Email or username';
sw.textContent=su?'I already have an account':(open?'New here? Create an account':'Have an invite code?');
f.pw.autocomplete=su?'new-password':'current-password';var pl=document.querySelector('label[for=ip]');if(pl)pl.textContent='Password';
if(focus)(x==='code'?f.code:(su?f.first:f.name)).focus();}
function pwMode(x,focus){md=x;B.classList.remove('su','code','ok');B.classList.toggle('fg',x==='forgot');B.classList.toggle('rs',x==='reset');m.textContent='';
t.textContent=x==='forgot'?'Forgot password?':'Set a new password';
s.textContent=x==='forgot'?'Enter the email you signed up with. We’ll send you a link to set a new one.'
  :'Pick a new password for your account. It signs you in right after.';
gt.textContent=x==='forgot'?'Send Me a Link':'Save Password';
f.pw.autocomplete='new-password';var pl=document.querySelector('label[for=ip]');if(pl)pl.textContent=x==='reset'?'New password':'Password';
var il=document.querySelector('label[for=in]');if(il)il.textContent='Email';
sw.textContent='Back to sign in';if(focus)(x==='reset'?f.pw:f.name).focus();}
fg.onclick=function(){mode('forgot',true);};
sw.onclick=function(){mode(md!=='in'?'in':(open?'new':'code'),true);};
/* iPhone Safari, first time: put Ryft on the Home Screen BEFORE making the account, so the account, ESPN, the welcome and
   alerts all happen in the app (a Home Screen app keeps its own sign-in, apart from Safari's). */
function hsStep(){if(!ios||app||NAT)return false;try{if(sessionStorage.getItem('ryft_web')==='1')return false;}catch(e){}
  B.classList.add('hs');document.getElementById('hsd').style.display='';document.getElementById('hsa').style.display='';
  if(inv){document.getElementById('hsv').textContent=inv;document.getElementById('hsc').hidden=false;}return true;}
document.getElementById('hsx').onclick=function(){try{sessionStorage.setItem('ryft_web','1');}catch(e){}
  B.classList.remove('hs');document.getElementById('hsd').style.display='none';document.getElementById('hsa').style.display='none';mode(md,true);};
function start(){
  if(rsc){mode('reset');B.classList.remove('wt');return;}
  if(inv){f.code.value=inv;mode('join');}
  else if(open&&(Q.get('new')==='1'||location.pathname==='/join'||!seen()))mode('new');
  else mode('in');
  if(md!=='in'&&!hsStep()&&!ios)f.first.focus();
  B.classList.remove('wt');}
var done=false;function once(){if(!done){done=true;start();}}
setTimeout(once,900);   /* a slow answer never holds the page: it shows sign-in, then switches if sign-ups are open */
fetch('/api/me',{credentials:'same-origin',cache:'no-store'}).then(function(r){return r.json();}).then(function(j){
  open=!!(j&&j.signup);if(done){if(md==='in'&&!f.name.value)start();else mode(md);}once();}).catch(once);
f.onsubmit=function(e){e.preventDefault();m.textContent='';var su=md!=='in',em=f.name.value.trim(),fn=f.first.value.trim();
  if(md==='forgot'){if(!/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(em)){bad('Enter your email.');f.name.focus();return;}go.disabled=true;
    fetch('/api/reset/ask',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({email:em}),credentials:'same-origin'})
    .then(function(r){if(!r.ok)throw 0;document.getElementById('okt').textContent='Got it. If '+em+' has an account, you’ll get a text with a link to set a new password, usually within a few hours.';
      B.classList.add('ok');t.textContent='Check your texts';s.textContent='';})
    .catch(function(){bad('No connection. Try again.');});return;}
  if(md==='reset'){if(f.pw.value.length<8){bad('Use at least 8 characters.');f.pw.focus();return;}go.disabled=true;
    fetch('/api/reset',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({code:rsc,password:f.pw.value}),credentials:'same-origin'})
    .then(function(r){return r.json().then(function(j){return [r,j];});}).then(function(x){if(x[0].ok){try{localStorage.setItem('ryft_acct','1');}catch(e){}
      if(ios&&!app&&!NAT){document.getElementById('okt').textContent='Your new password is saved. Open Ryft and sign in with it.';B.classList.add('ok');t.textContent='You’re all set';s.textContent='';return;}
      location.replace('/');}
      else bad(x[1].error||'That didn’t work.');}).catch(function(){bad('No connection. Try again.');});return;}
  if(su&&!fn){bad('Add your first name.');f.first.focus();return;}
  if(su&&!/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(em)){bad('Enter your email.');f.name.focus();return;}
  if(md==='code'&&!f.code.value.trim()){bad('Enter your invite code.');f.code.focus();return;}
  go.disabled=true;
  var b=su?{email:em,first:fn,password:f.pw.value}:{name:em,password:f.pw.value};if(su&&f.code.value)b.code=f.code.value.trim();
  fetch(su?'/api/signup':'/api/login',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(b),credentials:'same-origin'})
  .then(function(r){return r.json().then(function(j){return [r,j];});}).then(function(x){if(x[0].ok){
      try{localStorage.setItem('ryft_acct','1');if(su)localStorage.setItem('fh_name',fn);}catch(e){}
      var n=Q.get('next')||'';location.replace(/^\/(?!\/)[^\\]*$/.test(n)?n:'/');}else{bad(x[1].error||'That didn’t work.');}})
  .catch(function(){bad('No connection. Try again.');});};})();
</script></body></html>"""
import pagenav as _PN  # noqa: E402  (Back bar only when the app opened this page, e.g. Settings > Sign in)
import onboard as _OB  # noqa: E402  (the shared look of the setup pages)



LOGIN_PAGE = (LOGIN_PAGE.replace("__OBCSS__", _OB.CSS)
              .replace("__NAVCSS__", _PN.CSS).replace("__NAV__", _PN.bar("/", only_from_app=True)))
