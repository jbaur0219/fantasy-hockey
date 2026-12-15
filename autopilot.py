"""
AUTOPILOT: the app sets today's lineup by itself (user, 2026-12-10: friends "slowly forget to set their lineup";
"Auto lineups, moves one tap"; "call the lineup thing Autopilot"; "just add autopilot as a setting").

What it does: after each build goes live, while today's first game hasn't started, it works out today's lineup changes
(exactly the ones Today's To do and Roster > Lineup show) and makes them in ESPN through the same request as "Set lineup
for the week" (espn_write.do_day: worked out again on ESPN's own roster as it is right then, read back, logged).

What it never does: adds, drops, waiver claims or IR moves. A drop can't be undone, so those always need a tap.
Lineup changes can be undone in ESPN until each game starts.

The lineup logic is a line-for-line port of web/app.js (rdFixes, tdGoalies, tdFixes, ewLuOK, ewWeekKeys) for one day,
so Autopilot never does something the To do list wouldn't show. tests/test_autopilot.py runs both on the same data and
checks they agree. Change one, change the other.
"""
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

ET = ZoneInfo("America/New_York")
BAD = ("OUT", "INJURY_RESERVE", "SUSPENSION")
TD_GW = 0.5            # app.js TD_GW: a goalie starts only if his team is at least this likely to win
TD_SWAP = 0.5          # app.js TD_SWAP: a swap between two players who both play needs this many points
MAX_SENDS_A_DAY = 4    # a safety net: never more than this many Autopilot changes sent to ESPN in one day


def et_date(ms):
    return datetime.fromtimestamp(ms / 1000, timezone.utc).astimezone(ET).strftime("%Y-%m-%d")


LV_AL = {"LA": "LAK", "NJ": "NJD", "SJ": "SJS", "TB": "TBL", "UTAH": "UTA", "WAS": "WSH", "MON": "MTL", "CLB": "CBJ",
         "CLS": "CBJ", "NAS": "NSH", "VEG": "VGK", "WIN": "WPG"}    # app.js LV_AL


def _lv_ab(a):
    a = str(a or "").upper()
    return LV_AL.get(a, a)


def _line(D, home, away, ms):
    """app.js gmLine: the home team's win chance from D.wl ("ET date|HOME|AWAY"), or None."""
    want = (et_date(ms), _lv_ab(home), _lv_ab(away))
    for k, v in (D.get("wl") or {}).items():
        x = k.split("|")
        if len(x) == 3 and (x[0], _lv_ab(x[1]), _lv_ab(x[2])) == want:
            return float(v)
    return None


class Day:
    """One day of the matchup, seen the way app.js sees it (D.sb, D.mine, D.clock, D.streams.whatif)."""

    def __init__(self, D, si, now_ms):
        self.D, self.si, self.now = D, si, now_ms
        S = self.S = D.get("sb") or {}
        self.t = min(int(S.get("today") or 0), len(S.get("dates") or [1]) - 1)
        L = (D.get("rules") or {}).get("lineup") or {}
        self.L = {k: (L.get(k) if L.get(k) is not None else d) for k, d in (("F", 9), ("D", 5), ("UTIL", 1), ("G", 2))}
        P = (D.get("rules") or {}).get("pos") or {}
        self.P = {k: int(P.get(k) or 0) for k in ("C", "LW", "RW")}   # separate C / LW / RW spots (app.js rdPosN)
        k = ((D.get("rules") or {}).get("scale") or {}).get("sk")
        self.swap = TD_SWAP * (float(k) if k and float(k) > 0 else 1.0)  # app.js tdSwap
        C = D.get("clock") or {}
        dates = C.get("dates") or []
        self.fi = dates.index(S["dates"][si]) if S.get("dates") and S["dates"][si] in dates else -1
        self.W = {p.get("id"): p for p in ((D.get("streams") or {}).get("whatif") or {}).get("mine") or []}
        self.mine = self._mine()

    def _mine(self):
        m = list(self.D.get("mine") or [])
        me = next((t for t in self.D.get("teams") or [] if t.get("me")), None)
        x = (self.S.get("xp") or {}).get(str(me["id"])) if me else None
        if not x:
            return m
        have = {p["id"] for p in m}
        return m + [p for p in x if p["id"] not in have]

    def known(self):
        return bool((self.S.get("fl") or {}).get(str(self.si))) or self.si == self.t

    def sl(self, p):
        d = (self.S.get("fl") or {}).get(str(self.si))
        if d:
            return d.get(str(p["id"])) or "NA"
        return "NA" if p.get("nx") and self.si <= self.t else p.get("slot")

    def has_pos(self):
        return sum(self.P.values()) > 0

    def pos(self, p):
        """app.js rdPos: the C / LW / RW spot he is in that day (None = a plain F spot)."""
        d = (self.S.get("fp") or {}).get(str(self.si))
        if d:
            return d.get(str(p["id"]))
        if (self.S.get("fl") or {}).get(str(self.si)) and self.si != self.t:
            return None
        return p.get("ps")

    def fits_pos(self, b, a):
        """app.js rdFitsPos: can b take a's spot."""
        if not self.has_pos() or not a or self.sl(a) != "F":
            return True
        ps = self.pos(a)
        return not ps or not b.get("el") or ps in b["el"]

    def open_f(self, b, took):
        """app.js rdOpenF: an open forward spot b can fill ('C' | 'LW' | 'RW' | 'F'), or None."""
        n = {"C": 0, "LW": 0, "RW": 0, "F": 0}
        for p in self.mine:
            if self.sl(p) == "F":
                n[self.pos(p) or "F"] += 1
        plain = self.L["F"] - sum(self.P.values())
        for k in ("C", "LW", "RW"):
            if (not b.get("el") or k in b["el"]) and n[k] + took.get("F:" + k, 0) < self.P[k]:
                return k
        return "F" if n["F"] + took.get("F:F", 0) < plain else None

    def game(self, p):
        ws = self.S.get("ws") or {}
        if ws.get(p.get("tm")):
            return ws[p["tm"]][self.si] or None
        return ((self.S.get("tn") or {}).get(p.get("tm")) or None) if self.si == self.t else None

    def state(self, p):
        """(game, st, np): st 'none' | 'up' (not started) | 'started'; np = he won't play (injured, goalie not starting)."""
        g = self.game(p)
        if not g:
            return None, "none", False
        np = p.get("inj") in BAD or (self.si == self.t and p.get("grp") == "G" and bool(p.get("ns")))
        if self.si > self.t:
            return g, "up", np
        if self.si < self.t:
            return g, "final", np
        return g, ("up" if self.now < g[0] else "started"), np

    def up(self, p):
        g, st, np = self.state(p)
        return bool(g) and not np and st == "up"

    def val(self, p):
        w = self.W.get(p["id"])
        v = (w or {}).get("v")
        if v and 0 <= self.fi < len(v) and v[self.fi] is not None:
            return v[self.fi]
        return p.get("out") or 0

    def win(self, p):
        """app.js tdWin: the betting line the build published for his game (D.wl), else his value's win chance."""
        g = self.game(p)
        if g and g[0]:
            ln = _line(self.D, p.get("tm") if g[2] else g[1], g[1] if g[2] else p.get("tm"), g[0])
            if ln is not None:
                return ln if g[2] else 1 - ln
        w = (self.W.get(p["id"]) or {}).get("w")
        return w[self.fi] if w and 0 <= self.fi < len(w) and w[self.fi] is not None else None


def rd_fixes(d):
    """app.js rdFixes: a healthy bench skater who plays, into an open spot or in place of the lowest-projected starter who
    doesn't play that day."""
    out, used, took = [], set(), {}
    if d.si < d.t or not d.known():
        return out
    fits = {"F": ["F", "UTIL"], "D": ["D", "UTIL"], "G": ["G"]}
    bench = [p for p in d.mine if p.get("grp") != "G" and d.sl(p) == "BN" and d.up(p)]
    bench.sort(key=lambda p: -(p.get("out") or 0))
    for b in bench:
        cand = None
        for sl in fits.get(b.get("grp"), []):
            if cand and cand.get("empty"):
                continue
            have = [p for p in d.mine if d.sl(p) == sl]
            if sl == "F" and d.has_pos():
                op = d.open_f(b, took)
                if op:
                    took["F:" + op] = took.get("F:" + op, 0) + 1
                    cand = {"empty": sl}
                    continue
            elif len(have) + took.get(sl, 0) < d.L.get(sl, 0):
                cand = {"empty": sl}
                continue
            for a in have:
                g, st, np = d.state(a)
                if a["id"] not in used and d.fits_pos(b, a) and (not g or np) and (st == "up" or not g) and \
                        (not cand or (a.get("out") or 0) < (cand["a"].get("out") or 0)):
                    cand = {"a": a}
        if not cand:
            continue
        if cand.get("a"):
            used.add(cand["a"]["id"])
        if cand.get("empty") and (cand["empty"] != "F" or not d.has_pos()):
            took[cand["empty"]] = took.get(cand["empty"], 0) + 1
        out.append({"b": b, "a": cand.get("a"), "empty": cand.get("empty")})
    return out


def td_goalies(d):
    """app.js tdGoalies: at most your G spots, best first, only goalies whose team is at least TD_GW to win."""
    nG = d.L["G"]
    gs = [p for p in d.mine if p.get("grp") == "G" and d.sl(p) in ("G", "BN")]
    pick = [p for p in gs if d.up(p) and d.val(p) >= 0.1 and (d.win(p) is None or d.win(p) >= TD_GW)]
    pick = sorted(pick, key=lambda p: -d.val(p))[:nG]
    picked = {p["id"] for p in pick}
    in_g = [p for p in gs if d.sl(p) == "G"]
    open_ = max(0, nG - len(in_g))
    outs = sorted([p for p in in_g if p["id"] not in picked], key=lambda p: ((1 if d.up(p) else 0), d.val(p)))
    res = []
    for b in [p for p in pick if d.sl(p) == "BN"]:
        x = {"b": b, "a": None, "empty": None, "g": 1}
        if open_ > 0:
            open_ -= 1
            x["empty"] = "G"
        elif outs:
            a = outs.pop(0)
            x["a"] = a
            g, _, np = d.state(a)
            gain = d.val(b) - (d.val(a) if d.up(a) else 0)
            if g and not np and gain < d.swap:            # both play ('lower'): needs a real gap
                continue
        else:
            continue
        res.append(x)
    return res


def td_fixes(d):
    """app.js tdFixes: rdFixes + goalies + 'both play, start the better one' (TD_SWAP)."""
    out = rd_fixes(d)
    if d.si < d.t or not d.known():
        return out
    out = out + td_goalies(d)
    used = set()
    for x in out:
        used.add(x["b"]["id"])
        if x.get("a"):
            used.add(x["a"]["id"])
    mine = [p for p in d.mine if p.get("grp") != "G" and p["id"] not in used]
    bench = sorted([p for p in mine if d.sl(p) == "BN" and d.up(p)], key=lambda p: -d.val(p))
    fits = {"F": ["F", "UTIL"], "D": ["D", "UTIL"]}
    for b in bench:
        ok, best = fits.get(b.get("grp"), []), None
        for a in mine:
            if a["id"] in used or d.sl(a) not in ok or not d.up(a) or not d.fits_pos(b, a):
                continue
            if best is None or d.val(a) < d.val(best):
                best = a
        if best is None or d.val(b) - d.val(best) < d.swap:
            continue
        used.add(b["id"])
        used.add(best["id"])
        out.append({"b": b, "a": best, "empty": None})
    return out


def lu_ok(d, x):
    """app.js ewLuOK: only changes whose players' games haven't started (and not on a day that's over)."""
    S = d.S
    if S.get("sp0") is None or d.si < d.t or S.get("done"):
        return False
    g, st, _ = d.state(x["b"])
    if not g or st != "up":
        return False
    if x.get("a"):
        g, st, _ = d.state(x["a"])
        if g and st != "up":
            return False
    return True


def today_index(D, now_ms):
    S = D.get("sb") or {}
    dates = S.get("dates") or []
    k = et_date(now_ms)
    return dates.index(k) if k in dates else None


def plan(D, now_ms):
    """Today's lineup changes as the request "Set lineup for the week" sends for one day ({kind: 'day', ...}), or None."""
    si = today_index(D, now_ms)
    if si is None:
        return None
    req = day_plan(D, si, now_ms)
    if req:
        req["autopilot"] = True
    return req


def day_plan(D, si, now_ms, only=None):
    """One day's lineup changes as a {kind: 'day'} request (app.js ewWeekKeys for that day), or None. With only (a set
    of player ids): just the changes that put one of those players into the lineup."""
    S = D.get("sb") or {}
    if (D.get("rules") or {}).get("weekly"):
        return None                     # weekly-lineup league: the To do list's set-once changes (app.js wkFixes) need a tap
    if S.get("sp0") is None or S.get("done") or S.get("over") or not (0 <= si < len(S.get("dates") or [])):
        return None
    d = Day(D, si, now_ms)
    if si < d.t or not d.known():
        return None
    drop_t = {m["drop"]["id"] for m in (D.get("gameplan") or {}).get("moves") or []
              if m.get("t") == d.fi and m.get("drop")}
    fx = [x for x in td_fixes(d) if x["b"]["id"] not in drop_t and lu_ok(d, x)
          and (only is None or x["b"]["id"] in only)]
    if not fx:
        return None
    names, moves = {}, []
    for x in fx:
        names[str(x["b"]["id"])] = x["b"].get("n")
        if x.get("a"):
            names[str(x["a"]["id"])] = x["a"].get("n")
        moves.append({"start": x["b"]["id"], "bench": x["a"]["id"] if x.get("a") else None,
                      "spot": None if x.get("a") else x.get("empty")})
    idle = []
    for p in d.mine:
        if d.sl(p) not in ("F", "D", "UTIL", "G"):
            continue
        g, st, np = d.state(p)
        if not g or (np and st == "up"):
            idle.append(p)
    idle.sort(key=lambda p: p.get("out") or 0)
    return {"kind": "day", "sp": int(S["sp0"]) + si, "upto": int(S["sp0"]) + len(S["dates"]) - 1, "moves": moves,
            "names": names, "idle": [p["id"] for p in idle]}


def take_fl(D, fl):
    """app.js ewTakeFl: ESPN's lineup for each day, as read back after a day was set ({scoringPeriodId: {id: slot}})."""
    S = D.get("sb") or {}
    if S.get("sp0") is None or not fl:
        return
    S.setdefault("fl", {})
    for sp, lu in fl.items():
        si = int(sp) - int(S["sp0"])
        if 0 <= si < len(S.get("dates") or []):
            S["fl"][str(si)] = lu


def on_roster(D, pid):
    """He is on your roster in this build (today's, or tomorrow's after today's add lock), outside IR."""
    S = D.get("sb") or {}
    me = next((t for t in D.get("teams") or [] if t.get("me")), None)
    xp = ((S.get("xp") or {}).get(str(me["id"])) if me else None) or []
    return any(p.get("id") == pid and p.get("slot") != "IR" for p in list(D.get("mine") or []) + list(xp))


def describe(D, req):
    """'Start Kulich for Nazar, Start Hill' (last names), for the Settings sheet and the log."""
    if not req:
        return ""
    nm = req.get("names") or {}

    def last(pid):
        n = str(nm.get(str(pid)) or pid).split()
        return " ".join(n[1:]) if len(n) > 1 else (n[0] if n else str(pid))
    parts = []
    for m in req["moves"]:
        parts.append(f"Start {last(m['start'])}" + (f" for {last(m['bench'])}" if m.get("bench") is not None else ""))
    return ", ".join(parts)
