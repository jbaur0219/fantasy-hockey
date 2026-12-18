#!/usr/bin/env python3
"""
WHY DROP HIM, SPECIFICALLY (READ-ONLY): the one concrete story behind a suggested drop.

User, 2026-12-18, on "Why drop Simashev: Dmitri Simashev (second pair and second power-play unit), currently in your D
slot": the real reason was that Sergachev came back from injury and Simashev got bumped down the lineup. "The app
should give tailored reasons like this instead of such surface level stuff."

So the first reason for a drop is the most specific thing that changed for him, checked in this order:
  1. A teammate in his position came back to the lineup lately (missed MISS+ of the team's games, back within RECENT
     days) and since then his ice time fell, or the teammate holds the first power-play spot he doesn't.
  2. His ice time has fallen on its own (last few games against the ones before, or Daily Faceoff's last-5 trend).
  3. He has cooled off (last 15 days well under his season pace).
None when nothing specific stands out; the caller keeps its plain role line then.

Facts come from the game logs (gamelog.py: every played game with ice time) and the current lines (roles.py).
Nothing here changes which player is dropped; it only says why.

The add side gets the same treatment (user, 2026-12-18, "sure" to giving Why add the same): add_story(p) leads with a
teammate going out and him moving up, his ice time climbing, or a hot run.
"""
from datetime import datetime

import dashboard as D
import roles as R

STATE = {"logs": {}, "who": {}, "now": None}
RECENT_MS = 12 * 86400 * 1000     # a teammate's return counts for 12 days
MISS = 3                          # team games he must have missed to count as "came back"
TOI_FALL = 1.0                    # minutes a night lost since the return before we say he slid down
TREND_FALL = 2.0                  # minutes lost on his own (no return) before we call it out
COLD_GAP = 0.4                    # points a game under his season pace over the last 15 days
TOI_I = 9                         # ice-time seconds in a skater game-log row (gamelog.py)


def install(logs, site_data, now_ms):
    """Remember this build's game logs and every known player (yours, free agents, every league roster)."""
    who = {}
    for p in (site_data.get("mine") or []) + (site_data.get("fas") or []):
        who[str(p["id"])] = (p.get("n"), p.get("tm"), p.get("grp"), p.get("inj"), p.get("ret"))
    for t in site_data.get("teams") or []:
        for p in t.get("players") or []:
            who.setdefault(str(p["id"]), (p.get("n"), p.get("tm"), p.get("grp"), p.get("inj"), p.get("ret")))
    STATE.update(logs=logs or {}, who=who, now=now_ms)


def _last(n):
    return str(n or "").split(" ")[-1]


def _day(ms):
    return datetime.fromtimestamp(ms / 1000, D.et_zone()).strftime("%b %-d")


def _toi(rows):
    t = [r[TOI_I] / 60.0 for r in rows if len(r) > TOI_I and r[TOI_I]]
    return sum(t) / len(t) if t else None


def _role(p):
    """(ev, pp, short role like "the second pair and PP2" or "PP1", or None). The page data rounds ppu to a float, so
    it is made a whole number here: "PP2.0" showed on Jack's card (2026-12-18)."""
    ev = p.get("ev")
    try:
        pp = int(round(float(p.get("ppu") or 0)))
    except (TypeError, ValueError):
        pp = 0
    parts = ([R.TIER[ev]] if ev in R.TIER else []) + ([f"PP{pp}"] if pp in (1, 2) else [])
    if not parts:
        return ev, pp, None
    return ev, pp, ("the " if ev in R.TIER else "") + " and ".join(parts)


def _line(tm, name):
    """(ev, pp) on his team's current lines, or (None, 0)."""
    team = R.STATE["teams"].get(tm) or {}
    e = R._find(team, name) if team else None
    return (e.get("ev"), e.get("pp") or 0) if e else (None, 0)


def _ret_ms(ret):
    try:
        return int(datetime.strptime(ret, "%Y-%m-%d").replace(hour=12, tzinfo=D.et_zone()).timestamp() * 1000)
    except (TypeError, ValueError):
        return None


def returned(p):
    """The teammate in his position who most recently came back to the lineup: (name, date ms or None) or None.
    Either his game log shows a gap of MISS+ team games that ended within RECENT_MS, or he hasn't played in MISS+ team
    games but is on the current lines again and healthy (or due back within two days), so he's back before his first
    game shows up (Sergachev, 2026-12-17: still in an IR spot with a return date of that day)."""
    mine = STATE["logs"].get(str(p.get("id"))) or []
    if not mine:
        return None
    now = STATE["now"] or mine[0][0]
    dates = [r[0] for r in mine]
    best = None
    for tid, w in STATE["who"].items():
        n, tm, grp = w[0], w[1], w[2]
        inj, ret = (w[3], w[4]) if len(w) > 4 else (None, None)
        if tid == str(p.get("id")) or tm != p.get("tm") or grp != p.get("grp"):
            continue
        rows = STATE["logs"].get(tid) or []
        hit = None
        last = rows[0][0] if rows else 0
        if rows and sum(1 for d in dates if d > last) >= MISS and _line(tm, n)[0]:
            rm = _ret_ms(ret)
            if inj in (None, "ACTIVE") or (rm is not None and rm - now <= 2 * 86400 * 1000):
                hit = (n, rm if rm is not None and now - rm <= RECENT_MS else None, now)
        if hit is None:
            for a, b in zip(rows, rows[1:]):             # newest first: a is the game after the gap
                if now - a[0] > RECENT_MS:
                    break
                if sum(1 for d in dates if b[0] < d < a[0]) >= MISS:
                    hit = (n, a[0], a[0])
                    break
        if hit and (best is None or hit[2] > best[2]):
            best = hit
    return best and best[:2]


def story(p):
    """The most specific reason to drop this skater, or None."""
    if p.get("grp") not in ("F", "D"):
        return None
    me, rows = _last(p.get("n")), STATE["logs"].get(str(p.get("id"))) or []
    ev, pp, role = _role(p)
    back = returned(p)
    if back:
        n, at = back
        cut = at if at is not None else STATE["now"] or 0
        since, before = [r for r in rows if r[0] >= cut], [r for r in rows if r[0] < cut][:5]
        a, b = _toi(since), _toi(before)
        tev, tpp = _line(p.get("tm"), n)
        fell = a is not None and b is not None and b - a >= TOI_FALL
        lost_pp = tpp == 1 and pp != 1
        if role and (fell or lost_pp) or fell:
            t = _last(n)
            if at is None:
                out, moved = f"{t} is back, and {me}", "has slid to"
            elif at > (STATE["now"] or 0):
                out, moved = f"{t} is due back {_day(at)}, and {me}", "slides to"
            else:
                out, moved = f"{t} came back {_day(at)}, and {me}", "slid to"
            if role:
                out += f" {moved} {role}" + (f" while {t} has PP1." if lost_pp else ".")
                if fell:
                    out += f" His ice time is down to {a:.1f} min a night from {b:.1f}."
            else:
                out += f"'s ice time is down to {a:.1f} min a night from {b:.1f}."
            return out
    if len(rows) >= 5:
        a, b = _toi(rows[:3]), _toi(rows[3:8])
        if a is not None and b is not None and b - a >= TREND_FALL:
            return f"His ice time has dropped: {a:.1f} min a night over his last 3 games, down from {b:.1f}."
    if p.get("tr") is not None and p["tr"] <= -TREND_FALL and p.get("toi5") is not None:
        return (f"His ice time has dropped: {p['toi5']:.1f} min a night over his last 5 games, "
                f"{-p['tr']:.1f} min under his season average.")
    try:
        import league as L
        cats = L.cats()
    except Exception:
        cats = False
    rec, ppg = p.get("rec"), p.get("ppg")
    if (not cats and rec is not None and ppg is not None and (p.get("rgp") or 0) >= 4
            and rec <= ppg - COLD_GAP):
        return f"He has cooled off: {rec:.2f} pts a game over the last 15 days, against {ppg:.2f} on the season."
    return None



BAD = ("OUT", "INJURY_RESERVE", "SUSPENSION")


def went_out(p):
    """The teammate in his position who most recently went out hurt (still out, last game within RECENT_MS):
    (name, last game ms) or None."""
    now = STATE["now"]
    best = None
    for tid, w in STATE["who"].items():
        if tid == str(p.get("id")) or w[1] != p.get("tm") or w[2] != p.get("grp") or len(w) < 5 or w[3] not in BAD:
            continue
        rows = STATE["logs"].get(tid) or []
        if rows and now and now - rows[0][0] <= RECENT_MS and (best is None or rows[0][0] > best[1]):
            best = (w[0], rows[0][0])
    return best


def add_story(p):
    """The most specific reason to add this skater, or None. Never says "is on the" or ends in brackets: the move card
    (app.js mvRead) rewrites the plain role line by those patterns."""
    if p.get("grp") not in ("F", "D"):
        return None
    me, rows = _last(p.get("n")), STATE["logs"].get(str(p.get("id"))) or []
    ev, pp, role = _role(p)
    out = went_out(p)
    if out and role:
        n, at = out
        since, before = [r for r in rows if r[0] > at], [r for r in rows if r[0] <= at][:5]
        a, b = _toi(since), _toi(before)
        if a is not None and b is not None and a - b >= TOI_FALL:
            return (f"{_last(n)} went out {_day(at)}, and {me} moved up to {role}. "
                    f"His ice time is up to {a:.1f} min a night from {b:.1f}.")
        if not since and R.is_top(p.get("grp"), ev, pp):
            return f"With {_last(n)} out since {_day(at)}, {me} has moved up to {role}."
    if len(rows) >= 5:
        a, b = _toi(rows[:3]), _toi(rows[3:8])
        if a is not None and b is not None and a - b >= TREND_FALL:
            return f"His ice time is climbing: {a:.1f} min a night over his last 3 games, up from {b:.1f}."
    if p.get("tr") is not None and p["tr"] >= TREND_FALL and p.get("toi5") is not None:
        return (f"His ice time is climbing: {p['toi5']:.1f} min a night over his last 5 games, "
                f"{p['tr']:.1f} min over his season average.")
    try:
        import league as L
        cats = L.cats()
    except Exception:
        cats = False
    rec, ppg = p.get("rec"), p.get("ppg")
    if (not cats and rec is not None and ppg is not None and (p.get("rgp") or 0) >= 4
            and rec >= ppg + COLD_GAP):
        return f"He's heating up: {rec:.2f} pts a game over the last 15 days, against {ppg:.2f} on the season."
    return None
