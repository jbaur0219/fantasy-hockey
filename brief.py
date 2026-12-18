"""Your brief: Ryft's short daily note at the top of Today, and its top line in the morning push.

User, 2026-12-16: "how can we make Ryft like a personal assistant. i dont want to make it cheesy... personally advising
trades, and giving insight to free agent adds"; picked "B, then A" from the mockups and asked "Should A coincide with
that morning update notification?" (yes: the push carries the brief's top line and opens Today).

At most three lines, each something Today doesn't already say in numbers (the scoreboard has the score and win chance,
To do has today's moves and goalies):
  week : the story of the matchup from the games each side has left ("They have 4 more games left than you...")
  look : one free agent worth a look, never "add him" (rule "Leave room for discovery"): a top-six or PP1 skater whose
         ice time is climbing, not already in your game plan
  news : one thing about your own roster: a player due back within 3 days, else a clear luck run (Sell high /
         Don't sell low, the same cut-offs as the Trade finder's tags)
Written from the build's own numbers, never by an AI, so it costs nothing to run.
"""
from datetime import datetime

import dashboard as D
import roles as R

LOOK_TR = 1.5        # ice time up 1.5+ minutes a game over his last 5 (toi5 vs season), a real role change, not noise
LOOK_TOP = 40        # ...and among the best 40 healthy free-agent skaters (build.PROMO_TOP_FA)
LUCK_GP, LUCK_G, LUCK_ON = 12, 4.0, 0.6   # web/app.js luckOf: 12+ games, 4+ goals of luck, 0.6 x linemates' on-ice luck
BACK_DAYS = 3
BAD = ("OUT", "INJURY_RESERVE", "SUSPENSION", "DAY_TO_DAY")


def _last(n):
    return str(n or "").split()[-1] if n else ""


def _out_day(site_data):
    """The weekday the next matchup week starts ("Monday"), or ""."""
    ds = (site_data.get("clock") or {}).get("dates") or []
    try:
        from datetime import date, timedelta
        return (date.fromisoformat(ds[-1]) + timedelta(days=1)).strftime("%A") if ds else ""
    except ValueError:
        return ""


def _out(site_data):
    """(True, "Monday") when this week's moves are all used (user, 2026-12-18, after his last of 7 moves: "personalized
    tailored responses for all sorts of situations. Not just the same thing"), so no line tells him to make a move."""
    g = site_data.get("gameplan") or {}
    if g.get("unlimited") or g.get("moves_left") != 0:
        return False, ""
    ds = (site_data.get("clock") or {}).get("dates") or []
    try:
        from datetime import date, timedelta
        nx = (date.fromisoformat(ds[-1]) + timedelta(days=1)).strftime("%A") if ds else ""
    except ValueError:
        nx = ""
    return True, nx


def _week(site_data):
    m, sb = site_data.get("matchup"), site_data.get("sb") or {}
    if not m or m.get("solo") or m.get("over") or m.get("cats") or m.get("opp_id") is None:
        return None
    g = next((x for x in sb.get("games") or [] if x.get("b") == m["opp_id"]), None)
    if not g or g.get("al") is None or g.get("bl") is None:
        return None
    al, bl, opp = int(g["al"]), int(g["bl"]), m.get("opp_name") or "Your opponent"
    lead = float(m["me_now"]) - float(m["opp_now"])
    out, _ = _out(site_data)
    if int(m.get("days_left") or 0) <= 0:
        return None
    if al - bl >= 3:
        b = f"You have {al - bl} more games left than {opp}"
        t = ("So your lead should hold. Keep your lineup full." if lead >= 0
             else "That's enough to come back if your lineup stays full.")
    elif bl - al >= 3:
        b = f"{opp} has {bl - al} more games left than you"
        t = (("Expect your lead to shrink, so start everyone who plays." if lead >= 0
              else "Your moves are used, so closing the gap comes down to starting everyone who plays.") if out
             else ("Expect your lead to shrink. Every start you add counts." if lead >= 0
                   else "Your moves are how you close the gap."))
    else:
        b = f"Even on games left, {al} to {bl}"
        t = "This one comes down to who's hot, so start your best every night."
    return {"k": "week", "b": b, "t": t}


def _done(site_data, now_ms):
    """True once every lineup day of this week is locked: a pickup can't play for you again until next week."""
    c = site_data.get("clock") or {}
    try:
        return bool(c.get("dates")) and now_ms is not None and all(D.day_locked(c, i, now_ms) for i in range(len(c["dates"])))
    except Exception:
        return False


def _look(site_data, now_ms=None):
    plan = {(x.get("add") or {}).get("id") for x in (site_data.get("gameplan") or {}).get("moves") or []}
    sk = [p for p in site_data.get("fas") or [] if p.get("grp") in ("F", "D") and p.get("inj") not in BAD]
    best = sorted((p.get("out") or 0 for p in sk), reverse=True)
    bar = best[LOOK_TOP - 1] if len(best) >= LOOK_TOP else (best[-1] if best else 0)
    hits = [p for p in sk if p["id"] not in plan and (p.get("out") or 0) >= bar and (p.get("tr") or 0) >= LOOK_TR
            and R.is_top(p["grp"], p.get("ev"), int(p.get("ppu") or 0))]
    if not hits:
        return None
    p = max(hits, key=lambda x: (x.get("tr") or 0) + (x.get("out") or 0))
    role = R.phrase(p.get("ev"), int(p.get("ppu") or 0))
    own = p.get("own")
    t = (f"On {p['tm']}'s {role}, and his ice time is up {p['tr']:.1f} minutes a game over his last 5."
         + (f" {round(own)}% rostered." if own is not None else ""))
    out, nx = _out(site_data)
    if out or _done(site_data, now_ms):
        nx = nx or _out_day(site_data)
        t += (f" You're out of moves, so he's one to remember {('for ' + nx) if nx else 'next week'}." if out
              else f" Every lineup this week is locked, so he's one to remember {('for ' + nx) if nx else 'next week'}.")
    else:
        t += " Your call."
    return {"k": "look", "b": f"Worth a look: {p['n']}", "t": t, "id": p["id"],
            "s": f"Worth a look: {_last(p['n'])}, ice time up {p['tr']:.1f} min on the {role.split(' and ')[0]}."}


def _news(site_data, now_ms):
    today = datetime.fromtimestamp(now_ms / 1000, D.et_zone()).date()
    mine = site_data.get("mine") or []
    back = []
    for p in mine:
        r = p.get("ret")
        if not r or r == "season" or p.get("inj") in (None, "ACTIVE"):
            continue
        try:
            d = datetime.strptime(r, "%Y-%m-%d").date()
        except ValueError:
            continue
        n = (d - today).days
        if 1 <= n <= BACK_DAYS:
            back.append((n, d, p))
    if back:
        n, d, p = min(back, key=lambda x: x[0])
        when = "tomorrow" if n == 1 else d.strftime("%A")
        # imp: news worth a nudge after you've tapped Got it (a small dot on the Brief capsule, never reopening it)
        return {"k": "news", "b": f"{_last(p['n'])} is due back {when}", "id": p["id"], "imp": True,
                "t": "The plan already counts him from then, a little lower in case the date slips.",
                "s": f"{_last(p['n'])} is due back {when}."}
    runs = []
    for p in mine:
        if p.get("grp") == "G" or (p.get("gp") or 0) < LUCK_GP or p.get("gx") is None:
            continue
        lk = p["gx"] + (LUCK_ON * p["ogx"] if p.get("ogx") is not None else 0)
        if abs(lk) >= LUCK_G:
            runs.append((lk, p))
    if not runs:
        return None
    lk, p = max(runs, key=lambda x: abs(x[0]))
    g, xg, sg = int(p.get("g") or 0), p.get("ixg"), 1 if lk > 0 else -1
    why = []                                    # the same words as the Trade finder's tag (web/app.js luckOf)
    if sg * p["gx"] >= 1.5:
        why.append(f"{g} goal{'s' if g != 1 else ''} on {xg if xg is not None else g - p['gx']:.1f} expected")
    if p.get("ogx") is not None and sg * LUCK_ON * p["ogx"] >= 1.5:
        why.append(f"linemates {abs(p['ogx']):.0f} goals {'above' if lk > 0 else 'below'} expected with him on the ice")
    shots = ", ".join(why) if why else f"{g} goals"
    shots = shots[0].upper() + shots[1:]
    if lk > 0:
        return {"k": "news", "b": f"{_last(p['n'])} is running hot", "id": p["id"],
                "t": f"{shots}, so his points should cool off. A good time to shop him, if you'd sell.",
                "s": f"{_last(p['n'])} is running hot: a sell-high chance."}
    return {"k": "news", "b": f"Don't give up on {_last(p['n'])}", "id": p["id"],
            "t": f"{shots}, so his points should pick up. Not the time to sell.",
            "s": f"Don't give up on {_last(p['n'])}: his luck should turn."}


def brief(site_data, now_ms):
    """{"items": [...], "at": build time} or None when there's nothing worth saying. Each piece is an extra: one that
    fails is left out, never the whole brief."""
    items = []
    for fn in (lambda: _week(site_data), lambda: _look(site_data, now_ms), lambda: _news(site_data, now_ms)):
        try:
            x = fn()
        except Exception as e:
            print(f"  brief line skipped ({type(e).__name__}: {e})")
            x = None
        if x:
            items.append(x)
    return {"items": items, "at": now_ms} if items else None


def push_line(b):
    """The brief's line for the morning push: the free agent or roster news (the push already has the matchup)."""
    for x in (b or {}).get("items") or []:
        if x.get("s"):
            return x["s"]
    return None
