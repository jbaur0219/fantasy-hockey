#!/usr/bin/env python3
"""
Builds the site. READ-ONLY: it only reads ESPN and public stats; it never adds, drops, trades or changes anything.

Run:  python3 build.py     ->  writes site/index.html (+ the phone-app files and the morning alert text)

How it fits together
  1. Data: ESPN (your league, rosters, free agents, schedule), NHL.com (standings, ice time), MoneyPuck (expected goals)
     and DailyFaceoff (lines, power plays, starting goalies). enrich / starters / roles add those to every player.
  2. Model: streams (player values, drop rules, streams cards), core (the one move plan), goalies (start/bench),
     planner (week at a glance), weekplan (keeps the plan steady and tracks what you did), edge (schedule table).
  3. Page: web/page.html + web/app.css + web/app.js, with the data dropped in as JSON. The page is plain files now
     (no more text patching), so what you see in those files is exactly what ships.

Testing: FH_RECORD=snap.json.gz saves every web response; FH_REPLAY=snap.json.gz rebuilds offline from it
(see tools/replay.sh, tools/compare.py, tools/smoke.py and tests/).
"""
import json
import os
import sys
from datetime import datetime, timedelta
from pathlib import Path

import analyze as A
import brief as BR
import core as C
import dashboard as D
import dynasty as DY
import edge as EDG
import enrich as E
import gamelog as GL
import gameplan as GP
import pending as PN
import keep as KP
import league as L
import ledger as LG
import netcache as NC
import planner as PL
import playercard as PC
import pool as POOL
import pwa
import ranks as RK
import draft as DR
import record as RC
import recap as RCP
import playoffs as PO
import roles as R
import scoreboard as SBD
import nextroster as NR
import scout as SCT
import site_builder as SB
import starters as S
import streams as STR
import weekplan as WK

_base_slim = SB.slim
EXTRA = ("toi", "pp", "pps", "ixg", "gx", "ogx", "xgf", "gs", "qs", "gsax", "h60", "b60", "own_chg", "age", "dpk")


NHL_OK = {"on": False}


def slim_full(p, standings):
    """The page data for one player: the basics, NHL.com / MoneyPuck extras when loaded, and line roles."""
    d = _base_slim(p, standings)
    if NHL_OK["on"]:
        for k in EXTRA:
            if p.get(k) is not None:
                d[k] = SB.r3(p[k])
    if DY.active():                                        # keeper / dynasty: long-term per game (Trade lab)
        v = DY.dv(d)
        if v is not None:
            d["dv"] = SB.r3(v)
    ns = S.not_starting(p)
    if ns:
        d["ns"] = ns                                       # another goalie is in net today: the page shows no projection
    return STR.slim_roles(d, p)


REQUIRED = ("function gameplanRender", "function streamsRender", "function plannerRender", "function uiStart",
            "LK.start();", "function pcTag", "function wiResult", "function suggestFor", "uiToday")


def health_report(site_data, nhl_counts):
    """What data this build had, in plain English, for the badge at the top of the page and the alerts."""
    items, level = [], "ok"
    lines = R.health()
    if lines["state"] == "missing":
        level = "bad"
        items.append(lines["note"])
    elif lines["state"] != "live":
        level = "warn" if (R.STATE["cache_age_h"] or 0) > 24 or lines["state"] == "partial" else level
        items.append(lines["note"])
    if S.HEALTH["state"] in ("missing", "cached") and S.HEALTH["note"]:
        level = "warn" if level == "ok" and S.HEALTH["state"] == "missing" else level
        items.append(S.HEALTH["note"])
    sk, xg = nhl_counts
    if not sk:
        level = "bad"
        items.append("NHL.com stats could not be loaded, so projections are rougher than usual.")
    elif not xg:
        level = "warn" if level == "ok" else level
        items.append("MoneyPuck expected goals could not be loaded.")
    elif (E.STATE.get("mp", {}).get("skaters") or 0) > E.MP_STALE_H:
        level = "warn" if level == "ok" else level
        items.append(f"MoneyPuck expected goals are {E.STATE['mp']['skaters'] / 24:.0f} days old (it couldn't be reached since).")
    if not site_data.get("matchup"):
        items.append("This week's matchup was not found.")
    if not L.STATE["known"]:
        level = "warn" if level == "ok" else level
        items.append("Your league's settings couldn't be read, so the lineup (9 F, 5 D, 1 UTIL, 2 G) is assumed.")
    elif L.settings().approx:
        items.append("Approximated for your league: " + L.settings().approx + ".")
    return {"level": level, "items": items,
            "lines": lines["state"], "starters": S.HEALTH["state"],
            "healthy_plan": lines["state"] == "live" or (lines["state"] == "cached" and (R.STATE["cache_age_h"] or 0) <= 24)}


def scoring_weights(league):
    """This league's points per stat, as {ESPN stat id: points}, read from the league settings."""
    try:
        items = ((league.get("settings") or {}).get("scoringSettings") or {}).get("scoringItems") or []
        return {str(i["statId"]): i.get("points", 0) for i in items if i.get("points")}
    except Exception:
        return {}


CORE_SECTIONS = ("streams", "gameplan", "planner")   # the move advice; a build missing any of these is degraded


def write_health_file(site_data, now_ms):
    """site/health.json: a small summary the publish check (tools/publish_gate.py) compares with the live site."""
    h = site_data.get("health") or {}
    missing = [k for k in CORE_SECTIONS if not site_data.get(k)]
    out = {"level": h.get("level", "ok"), "items": h.get("items", []), "missing": missing,
           "core_ok": not missing, "at": now_ms}
    Path("site/health.json").write_text(json.dumps(out), encoding="utf-8")
    if missing:
        print("  DEGRADED: these sections failed: " + ", ".join(missing))


def _deadline(clock, i):
    """'7:00 PM' (Eastern): the day's first puck drop, after which nobody can be added for that day."""
    try:
        ms = clock["lock"][i]
        if not ms:
            return None
        return datetime.fromtimestamp(ms / 1000, D.et_zone()).strftime("%I:%M %p").lstrip("0")
    except Exception:
        return None


PULSE_FILE = "pulse.json"     # in the team's history folder: win chance before each day's games, for "up from 61%"
PULSE_MIN_MOVE = 0.03         # a move smaller than 3 points of win chance isn't news


def _last(name):
    """'Logan Thompson' -> 'Thompson' (the push has little room)."""
    parts = str(name or "?").split()
    return parts[-1] if parts else "?"


def _pts(x):
    return f"{float(x or 0):.1f}"


def record_pulse(site_data, now_ms, path=None):
    """Remember today's win chance while today's games haven't started (the last build before puck drop wins), per
    matchup. Tomorrow's morning update compares with it: "74%, up from 61% before last night's games". Returns the
    stored record ({"mp": ..., "days": {date: p}})."""
    import paths as PTH
    path = Path(path) if path else PTH.state("history") / PULSE_FILE
    try:
        rec = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(rec, dict):
            rec = {}
    except Exception:
        rec = {}
    m, sb, clock = site_data.get("matchup"), site_data.get("sb") or {}, site_data.get("clock")
    mp = sb.get("mp")
    if not m or mp is None or m.get("over"):
        return rec
    if rec.get("mp") != mp:
        rec = {"mp": mp, "days": {}}
    today = datetime.fromtimestamp(now_ms / 1000, D.et_zone()).strftime("%Y-%m-%d")
    if clock and clock.get("dates") and clock["dates"][0] == today and not D.day_locked(clock, 0, now_ms):
        rec.setdefault("days", {})[today] = round(float(m["p_win"]), 4)
        rec["days"] = dict(sorted(rec["days"].items())[-10:])
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(rec), encoding="utf-8")
        except Exception as e:
            print(f"  win-chance pulse not saved ({type(e).__name__}: {e})")
    return rec


def matchup_update(site_data, now_ms, pulse=None):
    """The daily matchup update (user, 2026-12-13, on ESPN's "Daily Matchup Update" with the score plus the league's top
    performers: "isn't very helpful"; then "condense the info"; 2026-12-18: "Super hard to look at"). Only YOUR
    matchup, each piece one Lock Screen line:
      title   : "Up 113.1–91.8 · 74% to win": the score and the chance
      night   : "Won last night 35.0–12.0 · Thompson 15.0": who won the night and your best (their best instead when
                you lost it)
      outlook : "Games left 18–14 · projected 168–141" (kept for the plain update; the push leaves it to the app)
    None when there is no head-to-head points matchup to talk about (categories, total points, no matchup, dead days)."""
    m, sb = site_data.get("matchup"), site_data.get("sb") or {}
    if not m or m.get("solo") or m.get("over") or L.cats() or m.get("opp_id") is None:
        return None
    g = next((x for x in sb.get("games") or [] if x.get("b") == m["opp_id"]), None)
    me_id = g["a"] if g else None
    me, them = float(m["me_now"]), float(m["opp_now"])
    pct = round(float(m["p_win"]) * 100)
    y = int(sb.get("today") or 0) - 1                   # last night, as a day of this matchup (-1: the week starts today)
    # the title is what the Lock Screen shows on one line, so it stops at the win chance (user, 2026-12-18: "80% to
    # win (was 75%)" wrapped onto a second line)
    if y < 0:
        title = f"New week vs {m.get('opp_name') or 'your opponent'} \u00b7 {pct}% to win"
    elif me == them:
        title = f"Tied at {_pts(me)} \u00b7 {pct}% to win"
    else:
        title = f"{'Up' if me > them else 'Down'} {_pts(me)}\u2013{_pts(them)} \u00b7 {pct}% to win"
    night = None
    if y >= 0:
        ad, bd = (g or {}).get("ad") or [], (g or {}).get("bd") or []
        a = ad[y] if y < len(ad) else None
        b = bd[y] if y < len(bd) else None
        bits = ([f"{'Won' if a > b else 'Lost' if b > a else 'Tied'} last night {_pts(max(a, b))}\u2013{_pts(min(a, b))}"]
                if a is not None and b is not None else [])
        day = (sb.get("dp") or {}).get(str(y)) or {}
        count = lambda tid: sorted([r for r in day.get(str(tid), []) if r[1] not in ("BN", "IR") and (r[2] or 0) > 0],
                                   key=lambda r: -r[2])
        best, theirs = count(me_id)[:2], count(m["opp_id"])[:1]
        if theirs and a is not None and b is not None and b > a:     # you lost the night: who beat you
            bits.append(f"their {_last(theirs[0][3])} {_pts(theirs[0][2])}")
        elif best:                                # your best one
            bits.append(f"{_last(best[0][3])} {_pts(best[0][2])}")
        night = " \u00b7 ".join(bits) or None
    out = []
    if g and g.get("al") is not None and g.get("bl") is not None:
        out.append(f"Games left {int(g['al'])}\u2013{int(g['bl'])}")
    if m.get("proj_me") is not None and m.get("proj_opp") is not None:
        out.append(f"projected {float(m['proj_me']):.0f}\u2013{float(m['proj_opp']):.0f}")
    return {"title": title, "night": night, "outlook": out}


def _short_time(t):
    """'1:00 PM' -> '1 PM', '7:30 PM' stays."""
    return t.replace(":00", "") if t else t


def _act_line(today, claims, nxt, by, safe, gp=None):
    """The update's first line, what to do, short enough for one Lock Screen line: "Add Hartman for Simashev by 1 PM
    (+2.1)", "3 moves by 7 PM (+4.0): add Fiala, Hill + 1". A quiet day says what it means for you, not a stock line
    (user, 2026-12-18: "less robotic and more situational"): out of moves, safely ahead, holding the last move."""
    when = f" by {by}" if by else ""
    gp = gp or {}
    ml = gp.get("moves_left")
    capped = ml is not None and not gp.get("unlimited")
    if today:
        gain = sum(float(x.get("gain") or 0) for x in today)
        g = f" (+{gain:.1f})" if gain > 0 else ""
        if len(today) == 1:
            x = today[0]
            s = (f"Move {_last(x['drop']['n'])} to IR, add {_last(x['add']['n'])}{when}{g}" if x.get("ir")
                 else f"Last move: add {_last(x['add']['n'])} for {_last(x['drop']['n'])}{when}" if capped and ml == 1
                 else f"Add {_last(x['add']['n'])} for {_last(x['drop']['n'])}{when}{g}")
        else:
            names = [_last(x["add"]["n"]) for x in today]
            s = (f"{len(today)} moves{when}{g}: add " + (" and ".join(names) if len(names) == 2
                                                           else f"{names[0]}, {names[1]} + {len(names) - 2}"))
        if safe and any("optional" in (x.get("ahead") or "") for x in today):
            s += ", optional"
        return s
    if claims:
        return f"Claim {_last(claims[0]['add']['n'])} today"
    if capped and ml == 0:
        return f"All {gp['limit']} moves in. It's down to who plays" if gp.get("limit") else \
            "All moves in. It's down to who plays"
    if safe:
        return "Nothing to do. You're safely ahead"
    if nxt:
        return f"Nothing today. Next: add {_last(nxt['add']['n'])} {nxt['day'].split()[0]}"
    if capped and ml == 1:
        return "Nothing today. Saving your last move"
    return "Nothing today. No pickup beats your lineup"


def _fix_line(text, by):
    """A lineup problem in a few words: "Bench Hill by 1 PM, Hart is in net", "Start Borgen over D'Astous by 7 PM"."""
    import re
    when = f" by {by}" if by else ""
    m = re.match(r"(.+?) is not starting today \((.+?) is in net\)\.(?: Swap in (.+?), who)?", text or "")
    if m:
        return (f"Start {_last(m.group(3))} over {_last(m.group(1))}{when}, {_last(m.group(2))} is in net" if m.group(3)
                else f"Bench {_last(m.group(1))}{when}, {_last(m.group(2))} is in net")
    m = re.match(r"Start (.+?) \(has a game today\) in place of (.+?) \(no game\)", text or "")
    if m:
        return f"Start {_last(m.group(1))} over {_last(m.group(2))}{when}, {_last(m.group(2))} has no game"
    return text


def _left(gp):
    """'3 moves left', 'last move left', 'all 7 moves used' for the push's outlook line."""
    ml = gp["moves_left"]
    if ml == 0:
        return f"all {gp['limit']} moves used" if gp.get("limit") else "all moves used"
    return "last move left" if ml == 1 else f"{ml} moves left"


def _quiet(gp):
    """The plain morning alert on a day with no move: what that means, not a stock 'no move to make'."""
    if gp.get("no_matchup"):
        return "You're off this week, so a pickup wouldn't score. I'll have a plan ready for your next matchup."
    ml = gp.get("moves_left")
    if ml == 0 and not gp.get("unlimited"):
        return "Your moves are in for the week, so today is about who plays."
    if ml == 1 and not gp.get("unlimited"):
        return "Nothing to do today. I'm holding your last move for an injury or a goalie change."
    return "Nothing to do today. No pickup beats your lineup yet."


def _todo_line(today, claims, nxt, dl, safe, gp=None):
    """The matchup update's to-do line, short: "Today before 7:00 PM: add Kartye, drop Nazar (+2.1)". With nothing to do,
    it says what the quiet day means for you (user, 2026-12-18: "less robotic and more situational"): out of moves,
    holding the last one, safely ahead, or when the next move is."""
    def mv(x):
        return (f"{_last(x['drop']['n'])} to IR, add {_last(x['add']['n'])}" if x.get("ir")
                else f"add {_last(x['add']['n'])}, drop {_last(x['drop']['n'])}")
    gp = gp or {}
    ml, lim = gp.get("moves_left"), gp.get("limit")
    capped = ml is not None and not gp.get("unlimited")
    if today:
        gain = sum(float(x.get("gain") or 0) for x in today)
        s = (f"Today{' before ' + dl if dl else ''}: " + "; ".join(mv(x) for x in today[:3])
             + (f" (+{gain:.1f})" if gain > 0 else "") + ".")
        if safe and any("optional" in (x.get("ahead") or "") for x in today):
            s += " Optional, you're safely ahead."
        elif capped and ml == len(today):
            s += " That's your last move this week." if ml == 1 else " That uses the rest of your moves."
    elif capped and ml == 0:
        s = f"All {lim} moves are in, so it's down to who plays." if lim else "Your moves are in, so it's down to who plays."
    elif safe:
        s = "Today: nothing to do, you're safely ahead. I'm saving your moves."
    elif nxt:
        s = f"Today: nothing to do. Next up {nxt['day'].split()[0]}: {mv(nxt)}."
    elif capped and ml == 1:
        s = "Today: nothing to do. I'm holding your last move for an injury or a goalie change."
    else:
        s = "Today: nothing to do. No pickup beats your lineup yet; I'll flag one if that changes."
    for x in claims[:1]:
        s += f" Claim {_last(x['add']['n'])} today."
    return s


def notify_texts(site_data, now_ms, pulse=None):
    """(morning alert, pre-game reminder or None). Every move on the plan is one to make, so the alert names them all."""
    clock = site_data.get("clock")
    gp = site_data.get("gameplan") or {}
    moves = gp.get("moves") or []
    first_open = 0
    if clock:
        first_open = next((i for i in range(len(clock["lock"])) if not D.day_locked(clock, i, now_ms)), None)
    label = clock["labels"][first_open] if clock and first_open is not None else datetime.fromtimestamp(now_ms / 1000, D.et_zone()).strftime("%a %b %d")
    is_today = bool(clock) and first_open is not None and \
        clock.get("dates", [None] * (first_open + 1))[first_open] == datetime.fromtimestamp(now_ms / 1000, D.et_zone()).strftime("%Y-%m-%d")
    dl = _deadline(clock, first_open) if clock and first_open is not None else None

    def line(m):
        out = f"move {m['drop']['n']} to IR" if m.get("ir") else f"drop {m['drop']['n']}"
        return f"add {m['add']['n']} ({m['add']['tm']}), {out} ({L.gain_text(m['gain'])})"

    today = [m for m in moves if first_open is not None and m.get("t") == first_open]
    claims = [m for m in moves if m.get("waiver") and first_open is not None and m.get("t") == first_open + 1]
    when = ("today" if is_today else label.split()[0]) + (f" before {dl}" if dl else "")
    parts = []
    if today:
        parts.append(f"Make {'this move' if len(today) == 1 else f'these {len(today)} moves'} {when}: "
                     + "; ".join(line(m) for m in today[:3]) + ".")
    else:
        parts.append(_quiet(gp))
        nxt = next((m for m in moves if first_open is None or m.get("t", 0) > first_open), None)
        if nxt:
            parts.append(f"Next: {nxt['day'].split()[0]}, {line(nxt)}.")
    for m in claims[:1]:
        parts.append(f"Put in a waiver claim for {m['add']['n']} today.")
    # today's lineup problems (a starter with no game, a goalie who isn't starting), the same ones the "Fix your lineup"
    # push names; the daily update carries them so they never arrive on their own before it (user, 2026-12-18)
    fixes = [i["text"] for i in lineup_items(site_data, now_ms)]
    if fixes:
        parts.insert(1, " ".join(fixes[:2]))
    m = site_data.get("matchup")
    if m and m.get("over") and not moves:          # dead days at the end of a matchup: nothing left to play or do
        res = "a win" if m["me_now"] > m["opp_now"] else "a loss" if m["opp_now"] > m["me_now"] else "a tie"
        parts = [f"No NHL games left this week. You finish {m['me_now']:.1f} to {m['opp_now']:.1f} "
                 f"against {m.get('opp_name') or 'your opponent'}, {res}."]
        pv = (site_data.get("weekplan") or {}).get("preview") or {}
        now = [x for x in pv.get("moves") or [] if x.get("now")]
        if now:                                   # leftover moves set up next week (weekplan.next_week)
            parts.append(f"Use this week's leftover moves now for next week: " + "; ".join(line(x) for x in now[:3]) + ".")
    mu = None
    try:
        mu = matchup_update(site_data, now_ms, pulse)
    except Exception as e:                        # an extra: the plain morning alert still goes out
        print(f"  matchup update skipped ({type(e).__name__}: {e})")
    if not mu and m and not (m.get("over") and not moves):
        parts.append(f"Win chance {m['p_win'] * 100:.0f}%.")
    if gp.get("moves_left") is not None and not gp.get("unlimited") and not (m and m.get("over") and not moves):
        parts.append(_left(gp).capitalize() + " this week.")
    h = site_data.get("health") or {}
    if h.get("level") == "bad":
        parts.append("Warning: " + " ".join(h.get("items", [])[:1]))
    morning = {"title": f"Your plan for {label}", "body": " ".join(parts), "url": "./", "tag": "fh-daily"}
    if mu:                                        # one push a day: the matchup, with today's to-do in the middle
        safe = float(m["p_win"]) >= C.SAFE_WIN and int(m.get("days_left", 99)) <= C.SAFE_DAYS   # ease off late, as the plan does
        nxt = None if today else next((x for x in moves if first_open is None or x.get("t", 0) > first_open), None)
        # Glanceable, like the best Lock Screen alerts (user, 2026-12-18, on the 7-line version: "This looks awful.
        # Super hard to look at"): the title is the score, then at most three short lines that each fit one line on
        # an iPhone: what to do (moves, then a lineup fix), then last night. Games left, projections, moves left and
        # the brief stay in the app, one tap away.
        by = _short_time(dl) if is_today else None
        act = _act_line(today, claims, nxt, by, safe, gp) if today or claims or not fixes else None  # a fix is the to-do
        acts = [act] + [_fix_line(t, by) for t in fixes[:1]]
        if h.get("level") == "bad":
            acts.append("Ryft's data is stale. Check before you move.")
        body = [a for a in acts if a][:2] + [mu["night"]]
        morning = {"title": mu["title"], "body": "\n".join(x for x in body if x), "url": "./?open=matchup", "tag": "fh-daily"}
        ctx = {"by": by, "safe": safe, "nxt": nxt, "stale": h.get("level") == "bad"}
    else:
        ctx = None
        bl = BR.push_line(site_data.get("brief"))
        if bl:                                    # Your brief's line (2026-12-16), only in the plain update
            morning["body"] += " " + bl
            morning["url"] = "./"
    # Help levels (user, 2026-12-18: Scout "for the diehards that dont want ryft to do everything for them"; Coach and
    # Autopilot get the accommodating features). Same moment, same time, a different job: Scout hears the facts and no
    # pick, Autopilot hears what it already did (the server adds that) and only the adds and drops that need an OK.
    # The server picks the one that fits the team's level when it sends (server.lv_payload).
    try:
        morning["lv"] = level_texts(site_data, mu, morning, today, claims, label, fixes, ctx)
    except Exception as e:                        # an extra: Coach's text goes to everyone
        print(f"  help-level alert texts skipped ({type(e).__name__}: {e})")
    nowd = datetime.fromtimestamp(now_ms / 1000, D.et_zone()).strftime("%Y-%m-%d")
    morning["badge"] = len(today) + len(claims) if is_today else 0   # Home Screen icon count (pwa.py service worker)
    morning["day"] = nowd                         # the server sends it at 11 AM that day (server.daily_tick)
    if fixes:
        morning["fix"] = [i["key"] for i in lineup_items(site_data, now_ms)]   # sent with it: no separate lineup push
    if clock and clock.get("dates") and clock["dates"][0] == nowd and clock.get("lock") and clock["lock"][0]:
        morning["lock"] = clock["lock"][0]        # ...or 90 minutes before an earlier first puck drop
    reminder = None
    if today and is_today:
        # the news in the title, like Today's banner (2026-12-16): "Add Fiala, add Hill" or "Add Fiala + 2 more";
        # the app icon already says Ryft, so no prefix
        names = [f"Add {_last(x['add']['n'])}" for x in today]
        title = ", ".join(names) if len(names) <= 2 else f"{names[0]} + {len(names) - 1} more"
        reminder = {"title": title,
                    "body": (f"Due by {dl}. " if dl else "") + "; ".join(line(x)[:1].upper() + line(x)[1:] for x in today[:3]) + ".",
                    "url": "./", "tag": "fh-reminder", "badge": len(today) + len(claims)}
    return morning, reminder


def lineup_fact(t):
    """A lineup fix said as a fact, with no pick in it, for Scout (user, 2026-12-18: the diehard level gets the facts and
    makes every call): "Start Borgen (has a game today) in place of Hintz (no game)." -> "Hintz has no game today;
    Borgen, on your bench, does". Anything else is already a fact and comes back as it is."""
    import re
    m = re.match(r"Start (.+?) \(has a game today\) in place of (.+?) \(no game\)", t or "")
    if m:
        return f"{_last(m.group(2))} has no game today; {_last(m.group(1))}, on your bench, does"
    m = re.match(r"(.+?) is not starting today \((.+?) is in net\)", t or "")
    if m:
        return f"{_last(m.group(1))} isn't starting today; {_last(m.group(2))} is in net"
    return t


def week_facts(site_data):
    """Scout's look at next week, the evening before it starts: your roster's games, the busiest and quietest nights,
    from the Schedule tab's next-week window (D.edge). Facts only, no plan."""
    nxt = next((w for w in site_data.get("edge") or [] if w.get("label") == "Next week"), None)
    mine = [p for p in site_data.get("mine") or [] if p.get("slot") != "IR" and p.get("ret") != "season"]
    if not nxt or not mine:
        return "Every team's nights are on the Schedule tab."
    rows = {r["tm"]: r for r in nxt.get("rows") or []}
    days = nxt.get("days") or []
    per = {d: 0 for d in days}
    for p in mine:
        for o in (rows.get(p.get("tm")) or {}).get("opps") or []:
            if o.get("d") in per:
                per[o["d"]] += 1
    tot = sum(per.values())
    if not tot:
        return "Every team's nights are on the Schedule tab."
    full = {"Mon": "Monday", "Tue": "Tuesday", "Wed": "Wednesday", "Thu": "Thursday", "Fri": "Friday",
            "Sat": "Saturday", "Sun": "Sunday"}
    hi = max(days, key=lambda d: per[d])
    lo = min(days, key=lambda d: per[d])
    s = f"Your roster has {tot} games next week. {full.get(hi, hi)} is the busiest night ({per[hi]})"
    s += f", {full.get(lo, lo)} the quietest ({per[lo]})." if per[lo] < per[hi] else "."
    return s + " Every team's nights are on the Schedule tab."


def level_texts(site_data, mu, morning, today, claims, label, fixes, ctx):
    """The daily update for Scout and Autopilot ({"scout": {title, body}, "auto": {title, body, fix}}); Coach's is
    `morning` itself. Same glanceable shape as Coach's (score in the title, at most three short lines).
    Scout: today's lineup facts (or games left) and last night, never a move or the brief's pick.
    Autopilot: the moves to make say "Needs your OK"; lineup fixes are left out because Autopilot makes them (the server
    adds what it did, or the fix itself if Autopilot couldn't)."""
    m, gp = site_data.get("matchup"), site_data.get("gameplan") or {}
    h = site_data.get("health") or {}
    if mu and ctx:
        facts = [lineup_fact(t) for t in fixes[:1]] or mu["outlook"][:1]
        stale = ["Ryft's data is stale."] if ctx["stale"] else []
        sc = {"title": mu["title"], "body": "\n".join(x for x in (facts + stale)[:2] + [mu["night"]] if x)}
        act = _act_line(today, claims, ctx["nxt"], ctx["by"], ctx["safe"], gp) if today or claims or not fixes else None
        if act and (today or claims):
            act = "Needs your OK: " + act[:1].lower() + act[1:]
        au = {"title": mu["title"], "body": "\n".join(x for x in [act] + stale[:1] + [mu["night"]] if x),
              "fix": [_fix_line(t, ctx["by"]) for t in fixes[:1]]}
        return {"scout": sc, "auto": au}
    warn = (" Warning: " + " ".join(h.get("items", [])[:1])) if h.get("level") == "bad" else ""
    capped = gp.get("moves_left") is not None and not gp.get("unlimited")
    if m and m.get("over") and not gp.get("moves"):
        res = "a win" if m["me_now"] > m["opp_now"] else "a loss" if m["opp_now"] > m["me_now"] else "a tie"
        sc = {"title": morning["title"],
              "body": f"No NHL games left this week. You finish {m['me_now']:.1f} to {m['opp_now']:.1f} against "
                      f"{m.get('opp_name') or 'your opponent'}, {res}.{warn}"}
    else:
        bits = [lineup_fact(t) for t in fixes[:2]]
        if m:
            bits.append(f"Win chance {m['p_win'] * 100:.0f}%.")
        if capped:
            bits.append(_left(gp).capitalize() + " this week.")
        sc = {"title": f"Your matchup, {label}", "body": (" ".join(bits) or "A quiet day for your lineup.") + warn}
    import re
    body = morning["body"]
    for t in fixes[:2]:                           # Autopilot makes the lineup fixes itself
        body = body.replace(" " + t, "").replace(t + " ", "").replace(t, "")
    if today:
        body = re.sub(r"^Make (?:this move|these \d+ moves) ", "Needs your OK ", body, count=1)
    body = re.sub(r" {2,}", " ", body).strip()
    return {"scout": sc, "auto": {"title": morning["title"], "body": body, "fix": fixes[:2]}}

INJURY_WORD = {"OUT": "is out", "INJURY_RESERVE": "is on injured reserve", "SUSPENSION": "is suspended"}


def return_phrase(ret, now_ms):
    """ESPN's expected return in a few words for a push: "out for the season", "expected back tomorrow / Saturday /
    Dec 12", or "" when there is no date or ESPN's date has already passed (a stale date is worse than none)."""
    if ret == "season":
        return "out for the season"
    try:
        from datetime import date, datetime
        from zoneinfo import ZoneInfo
        d = date.fromisoformat(ret)
        today = datetime.fromtimestamp(now_ms / 1000, ZoneInfo("America/New_York")).date()
    except (TypeError, ValueError):
        return ""
    n = (d - today).days
    if n <= 0:
        return ""
    if n == 1:
        return "expected back tomorrow"
    if n <= 6:
        return "expected back " + d.strftime("%A")
    return f"expected back {d.strftime('%b')} {d.day}"


def injury_alerts(site_data, now_ms):
    """{player id: push} for every player on your roster who is OUT / on IR / suspended and not already sitting in an IR
    spot. The server sends a push the first time a player shows up here (a new injury), with the plan's answer: the pickup
    that replaces him, or the plain statement that no pickup beats keeping him."""
    clock = site_data.get("clock")
    moves = (site_data.get("gameplan") or {}).get("moves") or []
    out = {}
    for p in site_data.get("mine") or []:
        if p.get("inj") not in INJURY_WORD or p.get("slot") == "IR" or p.get("irn"):   # irn: in IR from tomorrow
            continue
        mv = next((m for m in moves if (m.get("drop") or {}).get("id") == p["id"]), None) or (moves[0] if moves else None)
        rp = return_phrase(p.get("ret"), now_ms)
        head = f"{p['n']} {INJURY_WORD[p['inj']]}" + (f" ({rp})." if rp else ".")
        sw = next((a for a in site_data.get("alerts") or [] if a.get("swap") == p["id"]), None)
        if sw:                                       # a healthy player waits in IR: swap them, no drop (2026-12-04)
            body = f"{head} Swap him into IR for {sw['bn']}, who is healthy. Nobody is dropped."
        elif mv:
            dl = _deadline(clock, mv["t"]) if clock and mv.get("t") is not None else None
            when = mv["day"].split()[0] + (f" before {dl}" if dl else "")
            if (mv.get("drop") or {}).get("id") == p["id"]:     # the plan already replaces him
                act = f"{'Move' if mv.get('ir') else 'Drop'} {p['n']}{' to IR' if mv.get('ir') else ''} and add {mv['add']['n']}"
            else:
                act = f"Next move: add {mv['add']['n']}, drop {mv['drop']['n']}"
            body = f"{head} {act} ({mv['add']['tm']}) {when} ({L.gain_text(mv['gain'])})."
        else:
            body = f"{head} No pickup beats keeping him this week, so no move is needed."
        gl = p.get("gl")
        sc = head + (f" {p.get('tm') or 'His team'} plays {gl} more game{'s' if gl != 1 else ''} this week." if gl else "")
        if sw:
            sc += f" {sw['bn']} is healthy in an IR spot."
        out[str(p["id"])] = {"title": f"{p['n']} {INJURY_WORD[p['inj']]}",
                             "body": body, "url": "./", "tag": f"fh-injury-{p['id']}",
                             "lv": {"scout": {"body": sc}}}     # Scout: the news, no pickup (server.lv_payload)
    # Back from injury (user, 2026-12-04): a player still in an IR spot who is no longer OUT / IR / suspended. The server
    # pushes once per new key, so this fires the first build he shows up healthy, with the in-app alert's wording.
    for p in site_data.get("mine") or []:
        if p.get("slot") != "IR" or p.get("inj") in INJURY_WORD or p.get("irn"):
            continue
        txt = next((a["t"] for a in site_data.get("alerts") or [] if a.get("t", "").startswith(f"{p['n']} is healthy")), None)
        out[f"back-{p['id']}"] = {"title": f"{p['n']} is back",
                                  "body": txt or f"{p['n']} is healthy but still in an IR spot. Move him into your lineup.",
                                  "url": "./", "tag": f"fh-back-{p['id']}",
                                  "lv": {"scout": {"body": f"{p['n']} is healthy but still in an IR spot, so he scores "
                                                           f"nothing there."}}}
    return out


SWING_DAYS = 2            # the matchup swing alert only runs in the last two days of the matchup


def lineup_items(site_data, now_ms):
    """Today's lineup problems, only before the day's first puck drop while you can still fix them: [{key, text}]."""
    clock = site_data.get("clock")
    today = datetime.fromtimestamp(now_ms / 1000, D.et_zone()).strftime("%Y-%m-%d")
    if not (clock and clock.get("dates") and clock["dates"][0] == today and not D.day_locked(clock, 0, now_ms)):
        return []
    import re
    # a goalie who isn't starting with no one to swap in costs nothing where he sits (user, 2026-12-18: "does it even
    # matter if i bench hill. hes not taking up another spot"), so it's no push and no line in the update
    idle = re.compile(r"^.+ is not starting today \(.+ is in net\)\.$")
    return [{"key": a["t"], "text": a["t"], "short": _fix_line(a["t"], None),
              "fact": lineup_fact(a["t"])}
            for a in site_data.get("alerts") or [] if a.get("k") == "warn" and not idle.match(a.get("t") or "")]


def extra_alerts(site_data, now_ms):
    """What the server needs for the three 'stay up to date' alerts, as plain data (alerts_state.json):
      lineup    : today's lineup problems (a starter with no game while a bench player has one), only before the day's
                  first puck drop, when you can still fix them. Injured starters are left to the injury alert.
      swing     : the matchup numbers in the last two days, so the server can tell when your win chance moves a lot
      lookahead : next week's plan, written once per matchup for the server to send on the last evening."""
    out = {"lineup": None, "swing": None, "lookahead": None}
    clock = site_data.get("clock")
    today = datetime.fromtimestamp(now_ms / 1000, D.et_zone()).strftime("%Y-%m-%d")
    items = lineup_items(site_data, now_ms)
    if items:
        out["lineup"] = {"date": today, "items": items, "deadline": _deadline(clock, 0)}
    m = site_data.get("matchup")
    if m and not m.get("over") and int(m.get("days_left", 99)) <= SWING_DAYS:   # a decided week has no swing to call
        out["swing"] = {"p": round(float(m["p_win"]), 4), "me": round(float(m["me_now"]), 1),
                        "opp": round(float(m["opp_now"]), 1), "opp_name": m.get("opp_name") or "your opponent",
                        "days_left": int(m["days_left"])}
    wp = site_data.get("weekplan") or {}
    pv = wp.get("preview")
    if pv and wp.get("mp") is not None:
        mv = pv.get("moves") or []
        act = [a for a in pv.get("activate") or [] if a.get("back")]
        first = ""
        if act:
            first = "First, before any add: " + "; ".join(
                f"bring {a['back']['n']} back from IR" + (f" (drop {a['out']['n']})" if a.get("how") == "drop" and a.get("out")
                                                          else f" ({a['out']['n']} to IR)" if a.get("out") else "")
                for a in act) + ". "
        if mv:
            parts = [f"{x['day'].split()[0]}: add {x['add']['n']} ({x['add']['tm']}), drop {x['drop']['n']} "
                     + (f"({L.gain_text(x['gain'])})" if L.cats() else f"(+{x['gain']:.1f})") for x in mv[:3]]
            more = f" and {len(mv) - 3} more" if len(mv) > 3 else ""
            body = (f"Next week starts tomorrow. {first}Your plan has {len(mv)} move{'s' if len(mv) != 1 else ''}"
                    f" ({L.gain_text(pv['gain'])}): " + "; ".join(parts) + more + ".")
        else:
            body = f"Next week starts tomorrow. {first}No move is worth making yet; check again Monday morning."
        out["lookahead"] = {"mp": wp["mp"], "title": "Next week's plan", "body": body,
                            "lv": {"scout": {"title": "Next week starts tomorrow", "body": week_facts(site_data)}}}
    out["playoffs"] = playoff_alert(site_data, now_ms)
    out["promo"] = promo_state(site_data)
    return out


PROMO_TOP_FA = 40         # a promoted free agent is only worth an alert if he's among the best 40 healthy skaters left


def promo_top(grp, ev, ppu):
    """A role worth an alert: a forward on one of the top two lines (top six), or anyone on the first power-play unit."""
    return ppu == 1 or (grp == "F" and ev in ("F1", "F2"))


def promo_state(site_data):
    """Line promotions (user, 2026-12-11: "the app could be a little more interactive in sending notifications"). Every
    healthy free-agent skater with a known line role, with whether that role is top six / PP1. The server keeps the
    last build's roles and sends one push when a good free agent moves up into one (server.promo_alert). None when the
    line data didn't load, so a missing Daily Faceoff page never looks like a promotion."""
    if R.health()["state"] not in ("live", "cached"):
        return None
    plan = {(m.get("add") or {}).get("id") for m in (site_data.get("gameplan") or {}).get("moves") or []}
    sk = [p for p in site_data.get("fas") or [] if p.get("grp") in ("F", "D") and p.get("rl")
          and p.get("rl") != "Not listed" and p.get("inj") not in INJURY_WORD and p.get("inj") != "DAY_TO_DAY"]
    best = sorted((p.get("out") or 0 for p in sk), reverse=True)
    bar = best[PROMO_TOP_FA - 1] if len(best) >= PROMO_TOP_FA else (best[-1] if best else 0)
    fa = {}
    for p in sk:
        ev, ppu = p.get("ev"), int(p.get("ppu") or 0)
        fa[str(p["id"])] = {"n": p["n"], "tm": p.get("tm"), "pos": p.get("pos"), "top": promo_top(p["grp"], ev, ppu),
                            "role": R.phrase(ev, ppu), "tier": R.TIER.get(ev), "pp": ppu, "out": p.get("out") or 0, "ok": (p.get("out") or 0) >= bar,
                            "own": p.get("own"), "g7": p.get("g7") or 0, "plan": p["id"] in plan,
                            "drp": bool(p.get("drp"))}   # you just dropped him, nothing changed: no alert
    return {"fa": fa}


def _short_day(iso, fmt="%b %-d"):
    return datetime.strptime(iso, "%Y-%m-%d").strftime(fmt)


def playoff_alert(site_data, now_ms):
    """Two pushes a season about playoff trades (roadmap #7; the planner card is easy to miss in League > Trade lab):
    'open' with the first build on or after Feb 1, and 'eve' the day before the trade deadline. Each names the best
    trade target and the player to shop. None outside the planner's window (never before February)."""
    P = site_data.get("playoffs")
    if not P or not P.get("weeks"):
        return None
    now = datetime.fromtimestamp(now_ms / 1000, D.et_zone())
    today, dl = now.strftime("%Y-%m-%d"), P.get("deadline")
    if today < P["from"] or (dl and now_ms >= dl) or (not dl and today >= P["until"]):
        return None
    b, s = (P.get("buy") or [None])[0], (P.get("sell") or [None])[0]
    tips = []
    if b:
        tips.append(f"Best target: {b['n']} ({b['tm']}, {b['gt']} games, {b['edge']:+.1f})"
                    + (", on the block" if b.get("block") else ""))
    if s:
        tips.append(f"Shop {s['n']} ({s['tm']} plays {s['gt']})")
    tip = (". ".join(tips) + ".") if tips else "No playoff trade stands out right now."
    W = P["weeks"]
    dld = datetime.fromtimestamp(dl / 1000, D.et_zone()) if dl else None
    if dld and (dld.date() - now.date()).days == 1:
        t = dld.strftime("%-I:%M %p")
        return {"key": f"eve-{dld.date().isoformat()}", "title": "Trade deadline tomorrow",
                "body": f"Trades close tomorrow at {t}. {tip}", "lv": {"scout": {"body": f"Trades close tomorrow at {t}."}}}
    when = f" Trade deadline: {dld.strftime('%a %b %-d')}." if dld else ""
    return {"key": f"open-{P['from']}", "title": "Playoff trades",
            "body": f"Your playoffs are Weeks {W[0]['mp']}-{W[-1]['mp']} ({_short_day(W[0]['d0'])} to "
                    f"{_short_day(W[-1]['d1'])}).{when} {tip} More in League > Trade lab.",
            "lv": {"scout": {"body": f"Your playoffs are Weeks {W[0]['mp']}-{W[-1]['mp']} ({_short_day(W[0]['d0'])} to "
                                     f"{_short_day(W[-1]['d1'])}).{when} Every team's playoff-week games are in "
                                     f"League > Trade lab."}}}


def _room_alerts(site_data, gp):
    """The "X is healthy but still in an IR spot. Drop Y" alert follows the game plan's pick for him (core.room_plan:
    fewest points lost this week and long term, an injured player to IR first, no drop when a roster spot is open), so
    Today, the plan and the button agree."""
    pick = {a["back"]["id"]: a for a in gp.get("activate") or [] if a.get("back")}
    if not pick:
        return
    import re
    pat = r"Drop .*? and move him into your lineup\."
    out = []
    for a in site_data.get("alerts") or []:
        pk = pick.get(a.get("back"))
        if pk and not a.get("swap") and re.search(pat, a.get("t") or ""):
            o = pk.get("out")
            if not o:
                a = {k: v for k, v in a.items() if k not in ("drop", "dn")}
                a["t"] = re.sub(pat, "You have an open roster spot: move him into your lineup. Nobody is dropped.", a["t"])
            elif pk.get("how") == "drop" and a.get("drop") != o["id"]:
                a = dict(a, drop=o["id"], dn=o["n"],
                         t=re.sub(pat, f"Drop {o['n']} (the game plan's pick: costs the fewest points) and move him "
                                       f"into your lineup.", a["t"]))
        out.append(a)
    site_data["alerts"] = out


def reconcile_alerts(site_data):
    """Today's lineup alerts are built from the roster as it is now, before the game plan exists. When a move planned for
    today drops the goalie an alert says to swap in (seen 2026-11-27: "drop Adin Hill" next to "Swap in Adin Hill, who
    is listed to start"), rewrite that alert so the app and the push agree with the plan. The plan itself already counts
    the dropped player as gone from the move's day on, so nothing in the plan changes."""
    gp = site_data.get("gameplan") or {}
    _room_alerts(site_data, gp)
    today = {m["drop"]["n"]: m for m in gp.get("moves") or [] if m.get("t") == 0 and m.get("drop")}
    if not today:
        return
    out = []
    for a in site_data.get("alerts") or []:
        t = a.get("t") or ""
        for name, m in today.items():
            tail = f"Swap in {name}, who is listed to start."
            if tail not in t:
                continue
            add = m["add"]["n"]
            if m.get("g") == "G" and 0 in (m.get("cda") or []):
                new = f"Today's move drops {name}: add {add} and start him there instead."
            else:
                new = f"Today's move drops {name}, so he can't fill in."
            t = t.replace(tail, new)
        out.append(dict(a, t=t))
    site_data["alerts"] = out


def write_notify_payload(site_data, now_ms):
    """The morning push notification (notify_payload.json) and, when today has moves, the pre-game reminder
    (reminder_payload.json). The server sends the reminder with the pre-game build; the plan only lists moves you
    have not made yet, so a move you already made is never in it."""
    try:
        pulse = record_pulse(site_data, now_ms)
    except Exception as e:
        print(f"  win-chance pulse skipped ({type(e).__name__}: {e})")
        pulse = None
    morning, reminder = notify_texts(site_data, now_ms, pulse)
    Path("notify_payload.json").write_text(json.dumps(morning), encoding="utf-8")
    print(f"  alert text: {morning['title']} | {morning['body']}")
    rp = Path("reminder_payload.json")
    if reminder:
        rp.write_text(json.dumps(reminder), encoding="utf-8")
        print(f"  reminder text: {reminder['title']} | {reminder['body']}")
    elif rp.exists():
        rp.unlink()
    try:                                                    # who is hurt right now, with the plan's answer for each
        Path("injury_state.json").write_text(json.dumps(injury_alerts(site_data, now_ms)), encoding="utf-8")
    except Exception as e:
        print(f"  injury alerts skipped ({type(e).__name__}: {e})")
    try:
        Path("alerts_state.json").write_text(json.dumps(extra_alerts(site_data, now_ms)), encoding="utf-8")
    except Exception as e:
        print(f"  lineup / swing / lookahead alerts skipped ({type(e).__name__}: {e})")


def main():
    NC.install()
    try:
        _main()
    finally:
        NC.save()


def _main():
    import platforms
    cfg = A.get_config()
    plat = platforms.get(cfg)
    if plat.name == "espn":
        print("Reading your ESPN league...")
        data = A.fetch_all(cfg)
        data["pending"] = PN.fetch(cfg)                  # waiver claims you put in that have not processed yet (None: unreadable)
        base = f"https://lm-api-reads.fantasy.espn.com/apis/v3/games/fhl/seasons/{cfg['season']}"
        league = A.espn_get(f"{base}/segments/0/leagues/{cfg['league']}", cfg["cookies"],
                            params=[("view", "mSettings"), ("view", "mTeam"),
                                    ("view", "mMatchup"), ("view", "mMatchupScore")])
    else:                                               # Yahoo: read into the same shapes (platforms/yahoo.py)
        print(f"Reading your {plat.name.title()} league...")
        cfg["now_ms"] = NC.now_ms()
        data = plat.fetch_all()
        data["pending"] = None                          # pending claims aren't read on Yahoo yet
        league = plat.fetch_league()
    try:                                                # this league's own rules: lineup slots, move limits, scoring
        L.install(plat.settings(league))
    except Exception as e:                              # keep the defaults; the health badge says so
        L.install(L.DEFAULT, known=False, note=f"{type(e).__name__}: {e}")
    print(" ", L.summary())
    try:                                                # weekly-lineup leagues: the week locks at its first puck drop
        if D.set_week(league, cfg["team"], D.schedule_maps(data["schedules"])[1]):
            print(f"  weekly lineups: periods {L.WEEK['start']}-{L.WEEK['end']}, lock {L.WEEK['lock']}")
    except Exception as e:
        print(f"  weekly lock skipped ({type(e).__name__}: {e})")
    try:                                                # keeper / dynasty (dynasty.py); redraft changes nothing
        _ls = L.settings()
        DY.install(league, sum(_ls.lineup.values()) + _ls.bench)
    except Exception as e:
        DY.reset()
        print(f"  league type unread, treated as redraft ({type(e).__name__}: {e})")
    print(" ", DY.summary())
    standings = D.load_nhl_standings()
    abbr, _ = D.schedule_maps(data["schedules"])
    mp_now = (league.get("status") or {}).get("currentMatchupPeriod")
    KP.apply_env(mp_now)                                # "Keep him" list sent from the page with this refresh
    try:
        RC.install(data, cfg["season"])                 # season points for the track record
        if NC.STATE["mode"] != "replay":
            RC.fill_missing(cfg, mp_now)                # a dropped player on waivers is in no feed: ask ESPN for him
    except Exception as e:
        print(f"  track-record totals skipped ({type(e).__name__}: {e})")

    nhl_counts = (0, 0)
    print("Loading deeper stats...")
    try:
        nhl = E.load(cfg["season"])
        nhl_counts = (len(nhl["sk"]), sum(1 for d in nhl["sk"].values() if "ixg" in d))
        if nhl["sk"] or nhl["gk"]:
            E.install(nhl, abbr)
            NHL_OK["on"] = True
        else:
            print("  no deeper stats available")
    except Exception as e:
        print(f"  deeper stats failed ({type(e).__name__}: {e})")
    try:
        import odds as ODDS
        ODDS.install(ODDS.load())
    except Exception as e:
        print(f"  betting lines skipped ({type(e).__name__}: {e})")
    try:
        S.install(S.load())
    except Exception as e:
        print(f"  starting goalies skipped ({type(e).__name__}: {e})")
    try:
        R.install(R.load(set(abbr.values())), abbr)
        print(" ", R.summary())
    except Exception as e:
        print(f"  line roles skipped ({type(e).__name__}: {e})")
    STR.install()
    SB.slim = slim_full

    now_ms = NC.now_ms()
    site_data = SB.build_site_data(cfg, data, league, standings, now_ms)
    site_data["v"] = now_ms                                 # data version: the open app reloads when this changes
    site_data["scoring"] = scoring_weights(league)          # ESPN stat id -> points, for live points during games
    site_data["rules"] = L.page_data()                      # the league settings the model used
    site_data["rules"]["dyn"] = DY.page_data()              # league type: Settings > League type, Trade lab values
    if DY.active():
        site_data["dyn"] = DY.trade_weight(sum(L.settings().lineup.values()) + L.settings().bench)
    try:                                                    # the betting line each goalie value used, per game: every
        import odds as ODDS                                 # screen that shows a win chance reads it (app.js gmWinOf)
        site_data["wl"] = {"|".join(k): v for k, v in ODDS.STATE["by_game"].items()}
    except Exception:
        site_data["wl"] = {}
    _ab, _gm = D.schedule_maps(data["schedules"])
    site_data["g28"] = C.team_games(_gm, _ab, data["roster"].get("scoringPeriodId", 1), 28)   # trade values: next 4 weeks
    _sp0 = data["roster"].get("scoringPeriodId", 1)                # trade values: the rest of the regular season, so one
    _spn = max([int(k) for g in _gm.values() for k in g] or [_sp0])   # busy or light month can't make a star look like a streamer
    site_data["gros"] = C.team_games(_gm, _ab, _sp0, max(1, _spn - _sp0 + 1))
    site_data["grosw"] = round(max(1, _spn - _sp0 + 1) / 7, 2)
    try:                                                # Feb 1 to the playoffs: drops also count the playoff weeks
        import longterm as LTM
        LTM.set_playoffs(PO.window_days(league, _gm, now_ms, cfg.get("season"), data["roster"].get("scoringPeriodId")))
        if LTM.PLAYOFF["days"]:
            print(f"  long-term cost counts the playoff weeks ({len(LTM.PLAYOFF['days'])} days)")
    except Exception as e:
        print(f"  playoff window skipped ({type(e).__name__}: {e})")
    try:                                                # claims already in with ESPN count as made from the day they process
        _m0 = site_data.get("matchup")
        _n0 = max(1, min(int(_m0["days_left"]) if _m0 else 7, D.MAX_DAYS))
        site_data["pending"] = PN.resolve(data.get("pending"), cfg["team"], site_data, _n0)
        PL.PENDING["n"] = PN.count_this_week(site_data["pending"])
        for _c in site_data["pending"]:
            print(f"  pending claim: add {_c['add_n'] or _c['add']} drop {_c['drop_n'] or _c['drop']}"
                  f"{'' if _c['this_week'] else ' (lands next week)'}")
    except Exception as e:
        site_data["pending"] = []
        PL.PENDING["n"] = 0
        print(f"  pending claims skipped ({type(e).__name__}: {e})")
    PL.budget(league, cfg["team"])                      # this league's own weekly add limit, for every planner below
    try:
        _m = site_data.get("matchup")
        _nd = max(1, min(int(_m["days_left"]) if _m else 7, D.MAX_DAYS))
        site_data["clock"] = D.day_clock(data["schedules"], data["roster"].get("scoringPeriodId", 1), _nd, now_ms)
        lk = [i for i in range(_nd) if D.day_locked(site_data["clock"], i, now_ms)]
        PL.DAYS_LEFT["n"] = _nd - len(lk)                   # open days left, for leagues with a per-day add limit
        first = site_data["clock"]["lock"][0]
        print(f"  day lock: {site_data['clock']['labels'][0]} first puck "
              f"{datetime.fromtimestamp(first / 1000, D.et_zone()).strftime('%I:%M %p') if first else 'no games'}; "
              f"{len(lk)} day(s) already locked")
    except Exception as e:                                  # the page copes without it; never fail the build over this
        print(f"  day lock clock skipped ({type(e).__name__}: {e})")
    try:
        PC.annotate(site_data, data, now_ms)                # games left in this matchup, for the player card
    except Exception as e:
        print(f"  games-left skipped ({type(e).__name__}: {e})")
    # Game logs come before the plans: they carry ESPN's expected return dates, and the plan counts an injured player
    # again from his date (core.return_day). Read after the plan, every plan ignored them (2026-12-15: still Silaev
    # over Brink after PR #107).
    gamelog = None
    try:
        gamelog = GL.build(cfg, data, site_data, now_ms)  # recent games, for the Game log tab and Compare
        site_data["gl"] = {"n": len(gamelog["p"]), "v": now_ms}
        print(f"  return dates: {A.attach_returns(site_data, GL.LAST_RAW)} injured players")
        try:                                            # the specific "why drop him" story (dropwhy.py)
            import dropwhy as DW
            DW.install(gamelog["p"], site_data, now_ms)
        except Exception as e:
            print(f"  drop stories skipped ({type(e).__name__}: {e})")
    except Exception as e:                                  # the game log is an extra: never fail the build over it
        print(f"  game logs skipped ({type(e).__name__}: {e})")
    try:                                                # players you just dropped are never pitched back (recentdrops.py)
        import recentdrops as RD
        _rd = RD.update(site_data, data.get("pending"), cfg["team"], now_ms, logs=(gamelog or {}).get("p"))
        if _rd:
            print("  recent drops: " + ", ".join(f"{d.get('n') or k}{' (Ryft)' if d.get('ryft') else ''}"
                                                   for k, d in _rd.items()))
    except Exception as e:
        print(f"  recent drops skipped ({type(e).__name__}: {e})")
    real_mine, plan_mine = site_data["mine"], None
    try:                                                # today locked: plan from tomorrow's ESPN roster (nextroster.py)
        if NR.locked_today(data, now_ms):
            plan_mine, why = NR.plan_roster(cfg, data, site_data, standings, SB.slim)
            print(f"  tomorrow's roster: {why}")
            if plan_mine is not None:
                PC.annotate(dict(site_data, mine=plan_mine + [p for p in real_mine if p.get("nx")], fas=[], teams=[]),
                            data, now_ms)
                site_data["mine"] = plan_mine
    except Exception as e:
        print(f"  tomorrow's roster skipped ({type(e).__name__}: {e})")
        site_data["mine"] = real_mine
    try:                                                # keeper / dynasty: who is too valuable to stream
        DY.mark(site_data["mine"])
        if DY.active():
            _kn = {p["id"]: p["n"] for p in site_data["mine"]}
            print(f"  protected long term: {', '.join(sorted(_kn[i] for i in DY.MODE['keep_ids'] if i in _kn)) or 'none'}")
    except Exception as e:
        print(f"  long-term protection skipped ({type(e).__name__}: {e})")
    try:
        site_data["planner"] = PL.build(cfg, data, league, standings, now_ms, site_data)
    except Exception as e:
        print(f"  planner data failed ({type(e).__name__}: {e})")
    try:
        site_data["streams"] = STR.build(cfg, data, league, standings, now_ms, site_data)
        pl = site_data["streams"]["plan"]
        print(f"  move plan: {len(pl['moves'])} moves, +{pl['gain']} pts")
        for mv in pl["moves"]:
            print(f"     {mv['day']}: add {mv['add']['n']} drop {mv['drop']['n']} (+{mv['gain']})")
    except Exception as e:
        print(f"  streams data failed ({type(e).__name__}: {e})")
    try:
        mp = (league.get("status") or {}).get("currentMatchupPeriod")
        site_data["gameplan"] = GP.build(cfg, data, league, standings, now_ms, site_data, prev=WK.previous(mp))
        gp = site_data["gameplan"]
        print(f"  game plan: {len(gp['moves'])} of {gp['moves_left']} moves, +{gp['gain']} pts")
        for mv in gp["moves"]:
            print(f"     {mv['day']} [{mv['conf']}]: add {mv['add']['n']} drop {mv['drop']['n']} (+{mv['gain']}, cost {mv['cost']}, net {mv['net']}){' kept' if mv.get('kept') else ''}")
    except Exception as e:
        print(f"  game plan data failed ({type(e).__name__}: {e})")
    site_data["mine"] = real_mine                       # the page keeps today's slots (live views read them)
    try:
        reconcile_alerts(site_data)
    except Exception as e:                              # never fail the build over alert wording
        print(f"  alert reconcile skipped ({type(e).__name__}: {e})")
    site_data["health"] = health_report(site_data, nhl_counts)
    try:
        site_data["weekplan"] = WK.build(cfg, data, league, standings, now_ms, site_data,
                                         healthy=site_data["health"]["healthy_plan"])
    except Exception as e:                              # the locked plan is an extra: never fail the build over it
        print(f"  weekly plan skipped ({type(e).__name__}: {e})")
    if site_data.get("gameplan"):                       # small moves left off the list: back-end log only, never published
        hid = site_data["gameplan"].pop("small", None) or []
        if hid:
            print(f"  {len(hid)} small move(s) left off the list (logged privately): "
                  + "; ".join(f"{m['day']} add {m['add']['n']} drop {m['drop']['n']} ({m['net']:+.1f})" for m in hid))
    site_data["dga"] = D.defense_ranks(standings) or None   # Deep stats tab: opponent defense by goals against
    try:
        site_data["edge"] = EDG.build(cfg, data, league, standings, now_ms, site_data)
    except Exception as e:                                  # the schedule matrix is an extra: never fail the build over it
        print(f"  schedule edge skipped ({type(e).__name__}: {e})")
    try:
        site_data["sb"] = SBD.build(cfg, data, league, standings, now_ms)   # every matchup in the league, Matchups tab
        _xe = (site_data["sb"] or {}).pop("_xe", None) or {}
        if _xe:                                             # players only on a later day's ESPN lineup (see scoreboard.build)
            _ab, _ = D.schedule_maps(data["schedules"])
            site_data["sb"]["xp"] = {str(tid): [dict(SB.slim(p, standings), slot="NA", xd=1)
                                                for p in D.roster_players({"roster": {"entries": es}}, cfg["season"], _ab)]
                                     for tid, es in _xe.items()}
            print("  players only on a later day's lineup: " + "; ".join(
                f"team {t}: {', '.join(p['n'] for p in ps)}" for t, ps in site_data["sb"]["xp"].items()))
    except Exception as e:                                  # an extra: never fail the build over it
        print(f"  league scoreboard skipped ({type(e).__name__}: {e})")
    try:
        _rsb = site_data.get("sb") or {}
        _rslots = (_rsb.get("fl") or {}).get(str(_rsb.get("today"))) or {str(p["id"]): p["slot"] for p in site_data.get("mine") or []}
        site_data["record"] = RC.build(mp_now, write=NC.STATE["mode"] != "replay", sb=_rsb, me=cfg["team"],
                                   today_slots=_rslots)
        r = site_data["record"]
        if r:
            print(f"  track record: made {r['made']['n']} ({r['made']['pts']:+.1f} pts), "
                  f"skipped {r['skipped']['n']} ({r['skipped']['pts']:+.1f} pts), {r['untracked']} logged before tracking")
    except Exception as e:                                  # the track record is an extra: never fail the build over it
        print(f"  track record skipped ({type(e).__name__}: {e})")
    try:                                                    # Ryft's public track record (/record): players + points only
        if NC.STATE["mode"] != "replay" and RC.STATE.get("rows"):
            import trackrecord as TR
            print(f"  public track record: {len(TR.write(RC.STATE['rows'], mp_now, now_ms))} weeks")
    except Exception as e:                                  # an extra: never fail the build over it
        print(f"  public track record skipped ({type(e).__name__}: {e})")
    try:                                                    # opponent scouting for the matchup sheet (display only)
        _sab, _sgm = D.schedule_maps(data["schedules"])
        _sc = SCT.build(league, site_data, site_data.get("sb"), _sgm, _sab, data["roster"].get("scoringPeriodId", 1),
                        now_ms, cfg["team"], raw_tx=data.get("pending"), days_left=PL.DAYS_LEFT["n"])
        SCT.apply(site_data.get("sb"), _sc)
        if _sc:
            print(f"  scouting: {len(_sc)} teams; " + "; ".join(
                f"{t}: {v['n']} games, {v['mv']['left']} adds left, +{v.get('up', 0)} if they stream" for t, v in _sc.items()
                if t != str(cfg["team"]))[:400])
    except Exception as e:                                  # an extra: never fail the build over it
        print(f"  scouting skipped ({type(e).__name__}: {e})")
    try:                                                    # the week's recap card (Sunday night through Monday)
        site_data["recap"] = RCP.build(cfg, league, site_data.get("sb"), data, now_ms, RC.STATE.get("rows"),
                                       league.get("teams"), write=NC.STATE["mode"] != "replay")
        if site_data["recap"]:
            _r = site_data["recap"]
            print(f"  recap: week {_r['mp']} {_r['res']} {_r['me']['pts']}-{_r['op']['pts']}, "
                  f"MVP {(_r.get('mvp') or {}).get('n')}, {_r['mvn']} moves made ({_r['mvt']:+.1f}), "
                  f"pictures: {', '.join(_r.get('img') or {}) or 'none'}")
    except Exception as e:                                  # an extra: never fail the build over it
        print(f"  recap skipped ({type(e).__name__}: {e})")
    site_data["moment"] = RCP.moment_now(site_data.get("recap"), site_data.get("sb"))   # the pop-up after a week ends
    if site_data["moment"]:
        print(f"  week moment: {site_data['moment']['story']}: {site_data['moment']['title']}")
    site_data["df"] = dict(S.STATE.get("by_team") or {})   # today's starting goalies (Daily Faceoff), for the game page
    try:                                                    # playoffs planner (roadmap #7; the app shows it Feb 1 to the trade deadline)
        _pab, _pgm = D.schedule_maps(data["schedules"])
        site_data["playoffs"] = PO.build(league, site_data, _pgm, _pab, now_ms, cfg["team"],
                                         start_sp=(site_data.get("sb") or {}).get("sp0"), season=cfg.get("season"))
        print("  " + PO.summary(site_data["playoffs"]))
    except Exception as e:                                  # an extra: never fail the build over it
        print(f"  playoffs planner skipped ({type(e).__name__}: {e})")
    try:                                                    # Trade lab: each team's games week by week (help levels)
        site_data["gwk"] = PO.season_weeks(league, _pgm, _pab, start_sp=(site_data.get("sb") or {}).get("sp0"))
    except Exception as e:
        print(f"  weekly games for the Trade lab skipped ({type(e).__name__}: {e})")
    pool = None
    try:
        pool = POOL.build(cfg, data, site_data, standings, now_ms)   # everyone else ESPN lists, for search in the app
        site_data["pool"] = {"n": pool["n"], "v": now_ms}
        print(f"  player search: {pool['n']} more players")
    except Exception as e:                                  # search falls back to the players already in the page
        print(f"  player search list skipped ({type(e).__name__}: {e})")
    try:                                                    # one clear rank per player (player card, Compare)
        print(f"  player ranks: {RK.attach(site_data, pool)} players ranked")
    except Exception as e:                                  # an extra: never fail the build over it
        print(f"  player ranks skipped ({type(e).__name__}: {e})")
    try:                                                    # draft spot + how he got here (player card)
        print("  draft: %d picks, %d roster records" % DR.attach(site_data, cfg, data["roster"]))
    except Exception as e:                                  # an extra: never fail the build over it
        print(f"  draft info skipped ({type(e).__name__}: {e})")
    site_data["moves"] = []                      # the Game plan owns the move suggestions
    if os.environ.get("FH_FRIEND") == "1":       # a friend's team in the owner's league: "Do it in ESPN" only once the
        site_data["friend"] = 1                  # friend connects their own ESPN (app.js ewLinked, server /api/espn)
    if not site_data["mine"]:
        sys.exit("Couldn't find your team. Check LEAGUE_ID and TEAM_ID.")
    print(E.summary())
    miss = [p["n"] for p in site_data["mine"] if "toi" not in p and p["grp"] != "G"]
    if miss:
        print("  roster skaters without NHL stats:", ", ".join(miss))
    Path("site").mkdir(exist_ok=True)
    try:                                                    # Your brief (brief.py): an extra, never fails the build
        site_data["brief"] = BR.brief(site_data, now_ms)
    except Exception as e:
        print(f"  brief skipped ({type(e).__name__}: {e})")
        site_data["brief"] = None
    html_text = SB.render_site(site_data)
    missing = [k for k in REQUIRED if k not in html_text]
    if missing:                                            # never publish a page with a section silently missing
        sys.exit("Page is incomplete, not publishing it. Missing: " + ", ".join(missing))
    Path("full.html").write_text(html_text, encoding="utf-8")        # one-file copy for the test tools
    ver = SB.write_site(site_data, "site")                            # the published app: shell + data.json + version.json
    print(f"  app code {ver['code']}, data {ver['data']}")
    if gamelog is not None:
        Path("site/gamelog.json").write_text(json.dumps(gamelog, separators=(",", ":")), encoding="utf-8")
    if pool is not None:
        Path("site/pool.json").write_text(json.dumps(pool, separators=(",", ":"), ensure_ascii=True), encoding="utf-8")
    write_health_file(site_data, now_ms)
    try:
        st = LG.write_files(RC.STATE["rows"], "history", now_ms)   # back-end lifetime stats (not published)
        print(f"  lifetime stats: {st['suggested']} suggested, {st['scored']} scored, "
              f"made moves {st['made']['pts']:+.1f} pts")
    except Exception as e:                                  # the stats page is an extra: never fail the build over it
        print(f"  lifetime stats skipped ({type(e).__name__}: {e})")
    try:
        import backtest as BT                               # private: where the plan's bars should move (not published)
        bt = BT.write_files(RC.STATE["rows"], "history", now_ms)
        print(f"  backtest: {bt['scored']} of {bt['moves']} moves scored; "
              + "; ".join(f"{v['bar']} {v['call']}" for v in bt["verdicts"]))
    except Exception as e:                                  # an extra: never fail the build over it
        print(f"  backtest skipped ({type(e).__name__}: {e})")
    try:
        pwa.write_files("site")
        write_notify_payload(site_data, now_ms)
    except Exception as e:                                  # the app files and alert text are extras: never fail the build
        print(f"  phone app files skipped ({type(e).__name__}: {e})")
    m = site_data["matchup"]
    if m:
        print(f"Matchup vs {m['opp_name']}: {m['me_now']:.1f}-{m['opp_now']:.1f}, win chance {m['p_win']*100:.0f}%")
    for gd in site_data["goalies"]:
        p = gd["p"]
        print(f"  {p['n']}: outlook {p['out']:.2f}, start chance {int((p.get('sp') or 0)*100)}%, "
              f"vs xG {p.get('gsax')}")
        for r in gd["rows"]:
            print(f"     {r['day']} {'vs' if r['home'] else '@'} {r['opp']}: win {r['p']*100:.0f}% exp {r['e']:+.1f} -> {r['verdict']}")
    for mv in site_data["moves"]:
        print(f"  MOVE add {mv['add']['n']} ({mv['add']['out']:.2f}) drop {mv['drop']['n']} ({mv['drop']['out']:.2f})")
    for a in site_data["alerts"]:
        print("  ALERT:", a["t"])
    print(f"Saved the app to site/ ({len(html_text)//1024} KB as one page)")


if __name__ == "__main__":
    main()
