#!/usr/bin/env python3
"""
LIVE ACTIVITY: your fantasy matchup on the iPhone Lock Screen and in the Dynamic Island, kept live by the server.

The iPhone app (native/ios/App/RyftLive, RyftMatchAttributes.swift) draws it; this file decides what it says and when,
and sends it with Apple push (apns.send_live):
  - start: about 10 minutes before the first puck of a night when you have starters playing, with the push-to-start
    token the app gave us (POST /api/live/token, kind "start"). The app closed is fine.
  - update: about once a minute while a game with your or your opponent's starters is on, only when something shown
    changed. When one of your starters scores, that update lights the screen ("Goal · Kucherov") and the activity
    shows a GOAL banner for about two minutes.
  - end: once every game tonight with your or your opponent's starters is final; the last state stays on the Lock
    Screen for 30 minutes, then clears itself.

The numbers are the app's own, worked out the same way (web/app.js, kept in step on purpose):
  - live points per player from ESPN's public box score in the league's scoring, power-play and short-handed points
    from the scoring plays (lvBox, lvPP, lvSH, lvPPFix); the shootout scores nothing
  - the matchup score = the last update's score plus how far today's live count has moved (muNowLive / muG)
  - win chance redrawn from the moved projection with the update's spread (muNowLive); 100 / 0 once the week is decided
Everything here is a plain function of (published data, ESPN's answers, now), so it is tested without a network
(tests/test_liveact.py). The server's loop (server.live_loop) calls Live.tick about every 30 s; it reads ESPN only
inside a night's window, so it costs Railway nothing on a day without games.

Files (DATA_DIR): live_tokens.json (the phones' tokens: who, which team, start token, each activity's update token),
live_state.json (per account: tonight's phase, what was last sent, the goals already seen).
"""
import hashlib
import json
import math
import re
import threading
import unicodedata
import time
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

ET = ZoneInfo("America/New_York")
ESPN = "https://site.api.espn.com/apis/site/v2/sports/hockey/nhl/"   # refuses our server (403); see nhl_events
ALIAS = {"LA": "LAK", "NJ": "NJD", "SJ": "SJS", "TB": "TBL", "UTAH": "UTA", "WAS": "WSH", "MON": "MTL", "CLB": "CBJ",
         "CLS": "CBJ", "NAS": "NSH", "VEG": "VGK", "WIN": "WPG"}
SKATER = {"goals": "13", "assists": "14", "shotsTotal": "29", "hits": "31", "blockedShots": "32",
          "penaltyMinutes": "17", "plusMinus": "15", "faceoffsWon": "23", "faceoffsLost": "24"}
COUNTS = ("F", "D", "G", "UTIL")
LEAD_S = 10 * 60            # start this long before the first puck
GOAL_S = 120                # how long the GOAL banner stays
END_AFTER_S = 30 * 60       # the final state stays on the Lock Screen this long
STALE_S = 15 * 60           # no update for this long: iOS dims it as out of date
FETCH_S = 45                # read ESPN at most this often
MAX_PL = 4
NO_TEAM = object()           # team_for's answer for an account with no team (never the owner's by mistake)
RELAUNCH_S = 90             # an app launch with no running activity's token this long after it: the activity is gone


# ---------------------------------------------------------------- small helpers

def ab(a):
    a = str(a or "").upper()
    return ALIAS.get(a, a)


def et_date(ms):
    return datetime.fromtimestamp(ms / 1000, ET).strftime("%Y-%m-%d")


def et_clock(ms):
    """7 PM, 7:30 PM (the app's etTime without ":00")."""
    d = datetime.fromtimestamp(ms / 1000, ET)
    h = d.hour % 12 or 12
    return f"{h}{'' if d.minute == 0 else f':{d.minute:02d}'} {'PM' if d.hour >= 12 else 'AM'}"


def weight(D, stat):
    try:
        return float((D.get("scoring") or {}).get(stat) or 0)
    except (TypeError, ValueError):
        return 0.0


def ncdf(z):
    return 0.5 * (1 + math.erf(z / math.sqrt(2)))


def last_name(n):
    w = str(n or "").strip().split()
    return " ".join(w[1:]) if len(w) > 1 else (w[0] if w else "")


def initials(name):
    w = [x for x in re.split(r"[\s_\-]+", str(name or "")) if x and x[0].isalnum()]
    if not w:
        return "?"
    return (w[0][0] + (w[1][0] if len(w) > 1 else (w[0][1] if len(w[0]) > 1 else ""))).upper()


def team_hue(t):
    """The app's teamHue: the logo's color, else a steady color from the team id."""
    if t and t.get("hue") is not None:
        return float(t["hue"])
    try:
        tid = int(t.get("id")) if t else 1
    except (TypeError, ValueError):
        tid = 1
    return float(((tid or 1) * 67 + 200) % 360)


def pair_hues(me, opp):
    """The app's pairHues: two colors within 40 degrees of each other -> the opponent's turns 150 degrees."""
    a, b = team_hue(me), team_hue(opp)
    d = abs(a - b)
    if min(d, 360 - d) < 40:
        b = (b + 150) % 360
    return a, b


def short_det(det):
    """ESPN's '12:41 - 2nd' -> 'P2 12:41'; 'End of 2nd' -> 'End P2'; 'Final/OT' -> 'Final'."""
    s = str(det or "").strip()
    per = {"1st": "P1", "2nd": "P2", "3rd": "P3", "OT": "OT", "SO": "SO"}
    m = re.match(r"^(\d{1,2}:\d\d)\s*-\s*(1st|2nd|3rd|OT|\d?OT|SO)\b", s)
    if m:
        p = per.get(m.group(2), m.group(2))
        return f"{p} {m.group(1)}"
    m = re.match(r"^End of (?:the )?(1st|2nd|3rd|OT)", s, re.I)
    if m:
        return f"End {per.get(m.group(1), m.group(1))}"
    if re.match(r"^final", s, re.I):
        return "Final"
    return s[:12] or "Live"


# ---------------------------------------------------------------- ESPN's scoreboard and box scores

def parse_events(sb):
    out = []
    for e in (sb or {}).get("events") or []:
        try:
            c = (e.get("competitions") or [{}])[0]
            cs = c.get("competitors") or []

            def side(w):
                x = next((q for q in cs if q.get("homeAway") == w), {}) or {}
                return {"ab": ab((x.get("team") or {}).get("abbreviation")), "sc": int(float(x.get("score") or 0)),
                        "w": bool(x.get("winner")), "ls": [l.get("value") for l in x.get("linescores") or []]}
            st = ((e.get("status") or {}).get("type") or {})
            start = int(datetime.fromisoformat(str(e.get("date")).replace("Z", "+00:00")).timestamp() * 1000)
            out.append({"id": str(e.get("id")), "st": st.get("state") or "pre", "det": st.get("shortDetail") or "",
                        "start": start, "h": side("home"), "a": side("away")})
        except Exception:
            continue
    return out


def _strength(pl):
    st = pl.get("strength") or {}
    t = " ".join(str(x or "") for x in (st.get("text"), st.get("abbreviation"), st.get("name"),
                                        (pl.get("type") or {}).get("text"), (pl.get("type") or {}).get("abbreviation")))
    return str(st.get("id") or ""), t


def is_sh(pl):
    sid, t = _strength(pl)
    if sid == "703":
        return True
    return bool(re.search(r"short[- ]?hand|\bshg?\b", t, re.I) or re.search(r"\(SHG\)|short[- ]handed goal",
                                                                             pl.get("text") or "", re.I))


def is_pp(pl):
    sid, t = _strength(pl)
    if sid == "702" or pl.get("_pp"):
        return True
    if sid == "703" or re.search(r"short", t, re.I):
        return False
    return bool(re.search(r"power[- ]?play|\bppg?\b", t, re.I) or re.search(r"\(PPG\)|power[- ]play goal",
                                                                            pl.get("text") or "", re.I))


def scoring_plays(sm):
    """Real goals (no shootout), with power plays filled in from the team counts like the app (lvPPFix)."""
    pl = [p for p in (sm or {}).get("plays") or []
          if p.get("scoringPlay") and not (((p.get("period") or {}).get("number") or 0) >= 5)]
    for x in ((sm or {}).get("boxscore") or {}).get("teams") or []:
        tid, n = str((x.get("team") or {}).get("id")), None
        for q in x.get("statistics") or []:
            if q.get("name") == "powerPlayGoals" or re.match(r"^(power ?play goals|ppg)$",
                                                             str(q.get("label") or q.get("displayName") or ""), re.I):
                try:
                    n = float(q.get("displayValue") if q.get("displayValue") is not None else q.get("value"))
                except (TypeError, ValueError):
                    n = None
        if not n or n <= 0:
            continue
        mine = [p for p in pl if str((p.get("team") or {}).get("id")) == tid]
        have = len([p for p in mine if is_pp(p)])
        open_ = [p for p in mine if not is_pp(p) and not is_sh(p) and not p.get("emptyNet")]
        if have < n and open_ and len(open_) == n - have:
            for p in open_:
                p["_pp"] = 1
    return pl


def scorer(pl):
    """The goal scorer's athlete id: the first skater listed on the play."""
    for x in pl.get("participants") or []:
        if x.get("type") and re.search(r"goalie", str(x.get("type")), re.I):
            continue
        try:
            return int((x.get("athlete") or {}).get("id"))
        except (TypeError, ValueError):
            continue
    return None


def box_points(D, e, sm):
    """{athlete id: fantasy points in this game so far} in the league's scoring (the app's lvBox)."""
    pts, gks = {}, {}
    for t in ((sm or {}).get("boxscore") or {}).get("players") or []:
        tab = ab((t.get("team") or {}).get("abbreviation"))
        won = e["st"] == "post" and ((tab == e["h"]["ab"] and e["h"]["w"]) or (tab == e["a"]["ab"] and e["a"]["w"]))
        goalies = []
        for g in t.get("statistics") or []:
            keys = g.get("keys") or []
            for a in g.get("athletes") or []:
                try:
                    pid = int((a.get("athlete") or {}).get("id"))
                except (TypeError, ValueError):
                    continue
                st = a.get("stats") or []

                def val(n):
                    i = keys.index(n) if n in keys else -1
                    try:
                        return float(st[i]) if i >= 0 else 0.0
                    except (TypeError, ValueError, IndexError):
                        return 0.0
                if g.get("name") == "goalies":
                    ga = val("goalsAgainst")
                    sv = val("saves") if "saves" in keys else max(0.0, val("shotsAgainst") - ga)
                    pts[pid] = sv * weight(D, "6") + ga * weight(D, "4")
                    goalies.append((sv + ga, ga, pid))
                    gks[pid] = 1
                else:
                    pts[pid] = sum(val(k) * weight(D, s) for k, s in SKATER.items())
        if goalies:
            goalies.sort(reverse=True)
            _, ga, gid = goalies[0]
            ot = len(e["h"]["ls"]) > 3 or len(e["a"]["ls"]) > 3 or re.search(r"\b(OT|SO)\b", e.get("det") or "")
            if won:
                pts[gid] += weight(D, "1") + (weight(D, "7") if ga == 0 else 0)
            elif e["st"] == "post" and ot:
                pts[gid] += weight(D, "9")
    for stat, test in (("38", is_pp), ("39", is_sh)):
        w = weight(D, stat)
        if not w:
            continue
        for pl in scoring_plays(sm):
            if not test(pl):
                continue
            for x in pl.get("participants") or []:
                if x.get("type") and re.search(r"goalie", str(x.get("type")), re.I):
                    continue
                try:
                    pid = int((x.get("athlete") or {}).get("id"))
                except (TypeError, ValueError):
                    continue
                if pid in pts and pid not in gks:
                    pts[pid] += w
    return {k: round(v, 2) for k, v in pts.items()}


# ---------------------------------------------------------------- the NHL's own public feed (api-web.nhle.com)
#
# ESPN's public score feed answers 403 to our server (every pass failed on it, so no Live Activity ever started, Dec
# 2026). The NHL's own feed is open and is what the server already reads for game logs. These turn its answers into
# the same shapes as ESPN's (parse_events / a summary), so the scoring above stays one code path. Player ids in them
# are the NHL's; remap() swaps them for the league's (ESPN) ids by team + name.

NHL = "https://api-web.nhle.com/v1/"
ORD = {1: "1st", 2: "2nd", 3: "3rd"}


def nhl_events(score):
    """/v1/score/<date> -> parse_events' shape."""
    out = []
    for g in (score or {}).get("games") or []:
        try:
            gs = str(g.get("gameState") or "FUT").upper()
            st = "post" if gs in ("FINAL", "OFF") else "in" if gs in ("LIVE", "CRIT") else "pre"
            pd = g.get("periodDescriptor") or {}
            n, typ = int(pd.get("number") or g.get("period") or 0), str(pd.get("periodType") or "REG")
            per = "SO" if typ == "SO" else "OT" if typ == "OT" or n > 3 else ORD.get(n, "")
            clk = g.get("clock") or {}
            if st == "post":
                last = str(((g.get("gameOutcome") or {}).get("lastPeriodType")) or typ)
                det = "Final" + ("/" + last if last in ("OT", "SO") else "")
            elif st == "in":
                det = f"End of {per}" if clk.get("inIntermission") else f"{clk.get('timeRemaining') or ''} - {per}"
            else:
                det = ""
            a, h = g.get("awayTeam") or {}, g.get("homeTeam") or {}
            asc, hsc = int(a.get("score") or 0), int(h.get("score") or 0)
            periods = max(n, 3) if st != "pre" else 0
            start = int(datetime.fromisoformat(str(g.get("startTimeUTC")).replace("Z", "+00:00")).timestamp() * 1000)
            out.append({"id": str(g.get("id")), "st": st, "det": det, "start": start,
                        "h": {"ab": ab(h.get("abbrev")), "sc": hsc, "w": st == "post" and hsc > asc, "ls": [0] * periods},
                        "a": {"ab": ab(a.get("abbrev")), "sc": asc, "w": st == "post" and asc > hsc, "ls": [0] * periods}})
        except Exception:
            continue
    return out


def _strength_id(sit, scoring_home):
    """situationCode 'AwayGoalie AwaySkaters HomeSkaters HomeGoalie' -> ESPN's 701 even / 702 power play / 703 short.
    A pulled goalie's extra skater doesn't make it a power play."""
    try:
        ag, ask, hsk, hg = (int(c) for c in str(sit))
    except (TypeError, ValueError):
        return "701", False
    mine, theirs = (hsk - (1 - hg), ask - (1 - ag)) if scoring_home else (ask - (1 - ag), hsk - (1 - hg))
    empty = (ag if scoring_home else hg) == 0
    return ("702" if mine > theirs else "703" if mine < theirs else "701"), empty


def nhl_summary(box, pbp):
    """/gamecenter/<id>/boxscore + /play-by-play -> ESPN's summary shape (box_points, scoring_plays, scorer), plus
    "_who": {NHL id: [team, first name, last name]} for remap()."""
    pbp = pbp or {}
    home, away = pbp.get("homeTeam") or (box or {}).get("homeTeam") or {}, \
        pbp.get("awayTeam") or (box or {}).get("awayTeam") or {}
    home_id = home.get("id")
    tab = {home_id: ab(home.get("abbrev")), away.get("id"): ab(away.get("abbrev"))}
    who = {}
    for r in pbp.get("rosterSpots") or []:
        who[int(r.get("playerId") or 0)] = [tab.get(r.get("teamId"), ""), (r.get("firstName") or {}).get("default", ""),
                                             (r.get("lastName") or {}).get("default", "")]
    fo_w, fo_l, plays = {}, {}, []
    for p in pbp.get("plays") or []:
        d = p.get("details") or {}
        if p.get("typeDescKey") == "faceoff":
            for pid, bucket in ((d.get("winningPlayerId"), fo_w), (d.get("losingPlayerId"), fo_l)):
                if pid:
                    bucket[int(pid)] = bucket.get(int(pid), 0) + 1
        elif p.get("typeDescKey") == "goal":
            pd = p.get("periodDescriptor") or {}
            n = 5 if pd.get("periodType") == "SO" else int(pd.get("number") or 0)
            sid, empty = _strength_id(p.get("situationCode"), d.get("eventOwnerTeamId") == home_id)
            parts = [{"athlete": {"id": d[k]}, "type": t} for k, t in
                     (("scoringPlayerId", "scorer"), ("assist1PlayerId", "assister"), ("assist2PlayerId", "assister"))
                     if d.get(k)]
            plays.append({"id": str(p.get("eventId")), "scoringPlay": True, "period": {"number": n},
                          "team": {"id": str(d.get("eventOwnerTeamId"))}, "strength": {"id": sid}, "emptyNet": empty,
                          "participants": parts})
    sk_keys = list(SKATER)
    players = []
    for side, T in (("homeTeam", home), ("awayTeam", away)):
        S = ((box or {}).get("playerByGameStats") or {}).get(side) or {}
        skaters = []
        for x in (S.get("forwards") or []) + (S.get("defense") or []):
            pid = int(x.get("playerId") or 0)
            v = {"goals": x.get("goals"), "assists": x.get("assists"), "shotsTotal": x.get("sog"),
                 "hits": x.get("hits"), "blockedShots": x.get("blockedShots"), "penaltyMinutes": x.get("pim"),
                 "plusMinus": x.get("plusMinus"), "faceoffsWon": fo_w.get(pid, 0), "faceoffsLost": fo_l.get(pid, 0)}
            skaters.append({"athlete": {"id": pid}, "stats": [str(v[k] or 0) for k in sk_keys]})
            who.setdefault(pid, [ab(T.get("abbrev")), "", str((x.get("name") or {}).get("default") or "").split(". ")[-1]])
        goalies = []
        for x in S.get("goalies") or []:
            pid = int(x.get("playerId") or 0)
            if not x.get("shotsAgainst") and not x.get("goalsAgainst") and x.get("toi") in (None, "00:00"):
                continue                                   # the backup who never went in
            goalies.append({"athlete": {"id": pid},
                            "stats": [str(x.get("goalsAgainst") or 0), str(x.get("saves") or 0),
                                      str(x.get("shotsAgainst") or 0)]})
        players.append({"team": {"abbreviation": ab(T.get("abbrev"))},
                        "statistics": [{"name": "skaters", "keys": sk_keys, "athletes": skaters},
                                       {"name": "goalies", "keys": ["goalsAgainst", "saves", "shotsAgainst"],
                                        "athletes": goalies}]})
    return {"boxscore": {"players": players, "teams": []}, "plays": plays, "_who": who}


def _norm(s):
    s = unicodedata.normalize("NFKD", str(s or "")).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z ]", "", s.replace("-", " ")).strip()


def id_map(D, who):
    """NHL id -> the league's id for every rostered player in tonight's matchup, by team + last name (+ first name
    when two share it)."""
    me = next((t for t in D.get("teams") or [] if t.get("me")), None)
    op = _team(D, (D.get("matchup") or {}).get("opp_id"))
    by_last = {}
    for T in (me, op):
        for p in _roster(D, T) if T else []:
            w = _norm(p.get("n")).split()
            if w:
                by_last.setdefault((ab(p.get("tm")), w[-1]), []).append((w[0], p.get("id")))
    out = {}
    for nid, (tm, first, last) in who.items():
        cand = by_last.get((tm, (_norm(last).split() or [""])[-1])) or []
        if len(cand) > 1 and first:
            cand = [c for c in cand if c[0] == _norm(first).split()[0]] or cand[:0]
        if len(cand) == 1:
            try:
                out[nid] = int(cand[0][1])
            except (TypeError, ValueError):
                pass
    return out


def remap(D, sums):
    """The NHL summaries with the league's player ids in place of the NHL's (unmatched players get a negative id, so
    they never collide with a rostered one). ESPN-shaped summaries without "_who" pass through as they are."""
    out = {}
    for gid, sm in (sums or {}).items():
        if not sm or "_who" not in sm:
            out[gid] = sm
            continue
        m = id_map(D, sm["_who"])

        def fix(pid):
            try:
                pid = int(pid)
            except (TypeError, ValueError):
                return pid
            return m.get(pid, -pid)
        players = [dict(t, statistics=[dict(g, athletes=[dict(a, athlete={"id": fix((a.get("athlete") or {}).get("id"))})
                                                         for a in g.get("athletes") or []])
                                       for g in t.get("statistics") or []])
                   for t in (sm.get("boxscore") or {}).get("players") or []]
        plays = [dict(p, participants=[dict(x, athlete={"id": fix((x.get("athlete") or {}).get("id"))})
                                       for x in p.get("participants") or []]) for p in sm.get("plays") or []]
        out[gid] = {"boxscore": {"players": players, "teams": []}, "plays": plays}
    return out


# ---------------------------------------------------------------- the matchup tonight, from the published data

def _team(D, tid):
    return next((t for t in D.get("teams") or [] if t.get("id") == tid), None)


def _roster(D, T):
    S = D.get("sb") or {}
    base = list(D.get("mine") or []) if T.get("me") and D.get("mine") else list(T.get("players") or [])
    have = {p.get("id") for p in base}
    return base + [p for p in (S.get("xp") or {}).get(str(T.get("id"))) or [] if p.get("id") not in have]


def _slot(S, T, p, k):
    day = (S.get("fl") or {}).get(str(k)) if T.get("me") else None
    if not day:
        day = ((S.get("fa") or {}).get(str(k)) or {}).get(str(T.get("id")))
    if day:
        return day.get(str(p.get("id")), "NA")
    return p.get("slot")


def _game(S, p, k):
    ws = (S.get("ws") or {}).get(p.get("tm"))
    if ws:
        return ws[k] if k < len(ws) else None
    return (S.get("tn") or {}).get(p.get("tm"))


def _out(p):
    return p.get("inj") in ("OUT", "INJURY_RESERVE", "SUSPENSION") or (p.get("grp") == "G" and p.get("ns"))


def day_index(D, now_ms):
    S = D.get("sb") or {}
    try:
        return (S.get("dates") or []).index(et_date(now_ms))
    except ValueError:
        return -1


def starters(D, T, k):
    """A team's players in a counting spot tonight who have a game: [(player, [start_ms, opp, home])]."""
    S = D.get("sb") or {}
    out = []
    for p in _roster(D, T):
        if _slot(S, T, p, k) not in COUNTS:
            continue
        g = _game(S, p, k)
        if g:
            out.append((p, g))
    return out


def window(D, now_ms):
    """Tonight's first puck (ms) for your starters, or None when you have nobody playing / no matchup to show."""
    M, S = D.get("matchup") or {}, D.get("sb") or {}
    if not M or M.get("cats") or M.get("solo") or S.get("cat") or not S.get("games"):
        return None
    me = next((t for t in D.get("teams") or [] if t.get("me")), None)
    k = day_index(D, now_ms)
    if not me or k < 0:
        return None
    mine = [g for p, g in starters(D, me, k) if not _out(p)]
    return min(g[0] for g in mine) if mine else None


def teams_tonight(D, now_ms):
    """NHL teams whose games matter tonight (your and your opponent's starters)."""
    M = D.get("matchup") or {}
    k = day_index(D, now_ms)
    out = set()
    for T in (next((t for t in D.get("teams") or [] if t.get("me")), None), _team(D, M.get("opp_id"))):
        if T and k >= 0:
            out.update(ab(p.get("tm")) for p, _ in starters(D, T, k))
    return out


def attributes(D):
    M = D.get("matchup") or {}
    S = D.get("sb") or {}
    me = next((t for t in D.get("teams") or [] if t.get("me")), None) or {}
    op = _team(D, M.get("opp_id")) or {"id": M.get("opp_id"), "name": M.get("opp_name") or "Opponent"}
    mh, oh = pair_hues(me, op)
    k = max(0, min(int(S.get("today") or 0), len(S.get("dates") or [1]) - 1))
    mp = (D.get("gameplan") or {}).get("mp") or S.get("mp")
    wk = (f"Week {mp} · " if mp else "") + f"Day {k + 1} of {len(S.get('dates') or []) or 7}"
    return {"mn": str(me.get("name") or "You")[:40], "on": str(op.get("name") or M.get("opp_name") or "Opponent")[:40],
            "mi": initials(me.get("name")), "oi": initials(op.get("name") or M.get("opp_name")),
            "mh": round(mh, 1), "oh": round(oh, 1), "wk": wk}


def content(D, events, pts, now_ms, goal=None):
    """The ContentState (RyftMatchAttributes.ContentState) for right now, or None when there is nothing to show.
    events: ESPN's games today (parse_events); pts: {athlete id: live points} from box_points."""
    M, S = D.get("matchup") or {}, D.get("sb") or {}
    me = next((t for t in D.get("teams") or [] if t.get("me")), None)
    op = _team(D, M.get("opp_id"))
    k = day_index(D, now_ms)
    if not me or not op or k < 0 or not M or M.get("cats") or M.get("solo"):
        return None
    by_team = {}
    for e in events or []:
        if et_date(e["start"]) == S["dates"][k]:
            by_team[e["h"]["ab"]] = e
            by_team[e["a"]["ab"]] = e
    built = int((D.get("clock") or {}).get("built") or 0)
    spt = S.get("pt") or {}

    def side(T):
        tonight, any_live, shift, rows, counts = 0.0, False, 0.0, [], {"live": 0, "left": 0, "done": 0}
        for p, g in starters(D, T, k):
            e = by_team.get(ab(p.get("tm")))
            st = e["st"] if e else ("pre" if now_ms < g[0] else "in")
            if st == "pre":
                if _out(p):
                    continue
                counts["left"] += 1
                rows.append({"n": last_name(p.get("n")), "p": round(float(p.get("out") or 0), 1), "s": "pre",
                             "t": et_clock(g[0]), "_k": (2, g[0], -(p.get("out") or 0))})
                continue
            live = pts.get(int(p.get("id") or 0)) if e else None
            if _out(p) and live is None:
                continue                                   # injured or not starting: not part of tonight
            v = live if live is not None else spt.get(str(p.get("id")), spt.get(p.get("id")))
            if live is not None:
                any_live = True
                if e["start"] < built:          # started before the update: its points were in the score, not the projection
                    shift += round(live, 1) - float(spt.get(str(p.get("id")), spt.get(p.get("id"))) or 0)
            if v is None and (e is None or live is None) and st == "in":
                v = 0.0
            tonight += float(v or 0)
            if st == "post":
                counts["done"] += 1
            else:
                counts["live"] += 1
            rows.append({"n": last_name(p.get("n")), "p": round(float(v or 0), 1), "s": "final" if st == "post" else "live",
                         "t": "Final" if st == "post" else short_det(e["det"] if e else ""),
                         "_k": (0 if st != "post" else 1, -float(v or 0), 0)})
        return round(tonight, 1), any_live, shift, rows, counts

    tm, lm, sm_, rows, cm = side(me)
    to, lo, so, _, co = side(op)
    g0 = next((g for g in S.get("games") or [] if me.get("id") in (g.get("a"), g.get("b"))), None)
    A = bool(g0) and g0.get("a") == me.get("id")
    t = max(0, min(int(S.get("today") or 0), len(S.get("dates") or [1]) - 1))
    my_day = ((g0.get("ad") if A else g0.get("bd")) or [0] * 7)[t] if g0 else 0
    op_day = ((g0.get("bd") if A else g0.get("ad")) or [0] * 7)[t] if g0 else 0
    me_now, op_now = float(M.get("me_now") or 0), float(M.get("opp_now") or 0)
    if not S.get("done") and g0:
        if lm:
            me_now += tm - float(my_day or 0)
        if lo:
            op_now += to - float(op_day or 0)
    pw = float(M.get("p_win") or 0.5)
    pm, po = float(M.get("proj_me") or 0) + sm_, float(M.get("proj_opp") or 0) + so
    if M.get("sd") and (abs(sm_) >= 0.05 or abs(so) >= 0.05):
        pw = max(0.01, min(0.99, ncdf((pm - po) / float(M["sd"]))))
    every = [e for ab_, e in by_team.items() if ab_ in teams_tonight(D, now_ms)]
    last_day = k == len(S.get("dates") or []) - 1
    week_over = bool(M.get("over") or S.get("over") or S.get("done")) or (
        last_day and every and all(e["st"] == "post" for e in every) and cm["left"] == 0 and co["left"] == 0)
    if week_over:
        pw = 1.0 if me_now > op_now else 0.0 if op_now > me_now else 0.5
    if week_over:
        st = "week"
    elif cm["live"] == 0 and cm["left"] == 0 and cm["done"] > 0 and all(e["st"] == "post" for e in every):
        st = "final"
    elif cm["live"] > 0 or co["live"] > 0 or any(e["st"] == "in" for e in every):
        st = "live"
    else:
        st = "pre"
    rows.sort(key=lambda r: r["_k"])
    for r in rows:
        r.pop("_k", None)
    out = {"me": round(me_now, 1), "op": round(op_now, 1), "pw": int(round(pw * 100)), "live": cm["live"],
           "left": cm["left"], "done": cm["done"], "st": st, "pl": rows[:MAX_PL], "tm": tm, "to": to}
    if goal:
        out["goal"] = {"n": goal["n"], "p": goal["p"]}
    return out


def new_goals(D, events, summaries, now_ms, seen):
    """Your starters' goals tonight not in `seen` (scoring play ids): [(play id, scorer last name, points)]."""
    me = next((t for t in D.get("teams") or [] if t.get("me")), None)
    k = day_index(D, now_ms)
    if not me or k < 0:
        return []
    mine = {int(p.get("id") or 0): p for p, _ in starters(D, me, k)}
    out = []
    for e in events or []:
        for pl in scoring_plays(summaries.get(e["id"])):
            key = f"{e['id']}:{pl.get('id') or pl.get('sequenceNumber') or pl.get('text')}"
            if key in seen:
                continue
            pid = scorer(pl)
            if pid in mine:
                p = weight(D, "13") + (weight(D, "38") if is_pp(pl) else 0) + (weight(D, "39") if is_sh(pl) else 0)
                out.append((key, last_name(mine[pid].get("n")), round(p, 1)))
    return out


def all_goal_keys(events, summaries):
    return {f"{e['id']}:{pl.get('id') or pl.get('sequenceNumber') or pl.get('text')}"
            for e in events or [] for pl in scoring_plays(summaries.get(e["id"]))}


# ---------------------------------------------------------------- tokens, state and the nightly run

def _read(path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return default


def _write(path, obj):
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(obj, separators=(",", ":")), encoding="utf-8")
    tmp.replace(path)


TOKEN_RE = re.compile(r"^[0-9a-f]{32,400}$")


class Live:
    """One per server. load_data(team) -> the team's published data (dict) or None; send(token, env, body, priority)
    -> apns.send_live's answer; get(url) -> parsed JSON. team_for(user, saved) -> the team that account looks at now
    (NO_TEAM when it has none yet), so the Lock Screen follows Settings > Your teams instead of the team the phone's
    token happened to arrive with; without it, the team saved with the token."""

    def __init__(self, data_dir, load_data, send, get, log=print, now=time.time, team_for=None):
        self.dir, self.load_data, self.send, self.get, self.log, self.now = data_dir, load_data, send, get, log, now
        self.team_for = team_for
        self.tokens_f, self.state_f = data_dir / "live_tokens.json", data_dir / "live_state.json"
        self.lock = threading.Lock()
        self.cache = {"day": None, "at": 0, "events": [], "sum": {}, "sum_at": {}}
        self.again = set()                 # accounts that asked to start it again (Settings > Start now)

    def _team(self, user, u):
        """(found, team): the team this account's Live Activity shows. found is False for an account with no team yet
        (an open sign-up still on Add your team) or one that is gone: it never falls back to the owner's team."""
        if not self.team_for:
            return True, u.get("team")
        try:
            t = self.team_for(user, u.get("team"))
        except Exception:
            return False, None
        return (t is not NO_TEAM), (None if t is NO_TEAM else t)

    # ---- tokens from the phones (POST /api/live/token)
    def save_token(self, user, team, kind, token, env, act_id=None):
        tok = str(token or "").lower()
        if kind not in ("start", "update") or not TOKEN_RE.match(tok):
            return False
        env = "sandbox" if env == "sandbox" else "production"
        with self.lock:
            all_ = _read(self.tokens_f, {})
            u = all_.setdefault(user or "", {"start": {}, "acts": {}})
            u["team"] = team
            now = int(self.now())
            if kind == "start":
                u.setdefault("start", {})[tok] = {"env": env, "at": now}
                u["start"] = dict(sorted(u["start"].items(), key=lambda kv: -kv[1]["at"])[:3])
            else:
                aid = str(act_id or "")[:80]
                u.setdefault("acts", {})[aid] = {"tok": tok, "env": env, "at": now}
                u["acts"] = {k: v for k, v in u["acts"].items() if now - v["at"] < 2 * 86400}
            _write(self.tokens_f, all_)
        return True

    def _drop(self, user, tok):
        with self.lock:
            all_ = _read(self.tokens_f, {})
            u = all_.get(user)
            if not u:
                return
            u["start"] = {k: v for k, v in (u.get("start") or {}).items() if k != tok}
            u["acts"] = {k: v for k, v in (u.get("acts") or {}).items() if v.get("tok") != tok}
            _write(self.tokens_f, all_)

    # ---- ESPN, shared by every account, only inside a night's window
    def _espn(self, now_ms, teams):
        """Tonight's games and the box scores that matter, from the NHL's own feed (nhl_events / nhl_summary)."""
        day = datetime.fromtimestamp(now_ms / 1000 - 5 * 3600, ET).strftime("%Y-%m-%d")
        c = self.cache
        if c["day"] != day:
            c.update(day=day, at=0, events=[], sum={}, sum_at={}, said=0)
        if now_ms / 1000 - c["at"] >= FETCH_S:
            c["at"] = now_ms / 1000
            try:
                c["events"] = nhl_events(self.get(f"{NHL}score/{day}"))
            except Exception as ex:                    # keep the last answer; say so every 10 minutes, not every pass
                if now_ms / 1000 - c.get("said", 0) >= 600:
                    c["said"] = now_ms / 1000
                    self.log(f"live activity: NHL scores failed: {type(ex).__name__}: {ex}")
                return c["events"], c["sum"]
            for e in c["events"]:
                if e["st"] == "pre" or not (e["h"]["ab"] in teams or e["a"]["ab"] in teams):
                    continue
                if e["st"] == "post" and c["sum_at"].get(e["id"], 0) > e["start"] / 1000 + 4 * 3600:
                    continue                           # final and read after it ended: done
                try:
                    c["sum"][e["id"]] = nhl_summary(self.get(f"{NHL}gamecenter/{e['id']}/boxscore"),
                                                    self.get(f"{NHL}gamecenter/{e['id']}/play-by-play"))
                    c["sum_at"][e["id"]] = now_ms / 1000
                except Exception as ex:
                    self.log(f"live activity: box score {e['id']} failed: {type(ex).__name__}")
        return c["events"], c["sum"]

    def tick(self):
        """One pass for every account with a phone that can show it. Never raises."""
        tokens = _read(self.tokens_f, {})
        if not tokens:
            return
        state = _read(self.state_f, {})
        now = self.now()
        now_ms = int(now * 1000)
        changed = False
        for user, u in tokens.items():
            try:
                if self._user(user, u, state.setdefault(user, {}), now, now_ms):
                    changed = True
            except Exception as ex:
                self.log(f"live activity for {user or 'owner'} failed: {type(ex).__name__}: {ex}")
        if changed:
            _write(self.state_f, state)

    def _user(self, user, u, st, now, now_ms):
        found, team = self._team(user, u)
        D = self.load_data(team) if found else None
        if not D:
            return False
        today = et_date(now_ms)
        if st.get("day") != today:
            st.clear()
            st.update(day=today, phase="idle", seen=None)
        if u.get("off"):
            if st.get("phase") == "started":
                acts = [(aid, a) for aid, a in (u.get("acts") or {}).items() if a.get("at", 0) >= st.get("started_at", 0) - 60]
                if acts:
                    self._push(user, acts, {"aps": {"timestamp": int(now), "event": "end",
                                                    "content-state": st.get("cs") or {}, "dismissal-date": int(now)}}, 10)
                st["phase"] = "ended"
                return True
            return False
        if user in self.again or (user or "") in self.again:
            self.again.discard(user or "")
            if st["phase"] in ("started", "ended"):
                st.update(phase="idle", restarts=0)
        if st["phase"] == "ended":
            return False
        first = window(D, now_ms)
        if first is None or now_ms < first - LEAD_S * 1000:
            return False
        teams = teams_tonight(D, now_ms)
        events, sums = self._espn(now_ms, teams)
        sums = remap(D, sums)
        pts = {}
        for e in events:
            if e["id"] in sums:
                pts.update(box_points(D, e, sums[e["id"]]))
        alert = None
        if st.get("seen") is None:
            st["seen"] = sorted(all_goal_keys(events, sums))      # goals before we started are never replayed
        else:
            for key, name, p in new_goals(D, events, sums, now_ms, set(st["seen"])):
                st["goal"] = {"n": name, "p": p, "at": now}
                alert = {"title": f"Goal · {name}", "body": f"+{p:.1f} for you", "sound": "default"}
            st["seen"] = sorted(all_goal_keys(events, sums) | set(st["seen"]))
        goal = st.get("goal") if st.get("goal") and now - st["goal"]["at"] < GOAL_S else None
        cs = content(D, events, pts, now_ms, goal)
        if cs is None:
            return True
        if alert:
            lead = "You lead" if cs["me"] > cs["op"] else "You trail" if cs["me"] < cs["op"] else "Tied"
            alert["body"] = f"+{goal['p']:.1f} · {lead} {cs['me']:.1f}–{cs['op']:.1f}"
        done = bool(events) and all(e["st"] == "post" for e in events if e["h"]["ab"] in teams or e["a"]["ab"] in teams) \
            and cs["left"] == 0 and cs["live"] == 0
        digest = hashlib.sha1(json.dumps(cs, sort_keys=True).encode()).hexdigest()
        if st["phase"] == "idle":
            if done:
                st["phase"] = "ended"
                return True
            return self._start(user, u, st, D, cs, now, digest)
        acts = [(aid, a) for aid, a in (u.get("acts") or {}).items() if a.get("at", 0) >= st.get("started_at", 0) - 60]
        if self._gone(u, st, acts, now):
            st.update(phase="idle", restarts=st.get("restarts", 0) + 1)
            self.log(f"live activity for {user or 'owner'}: gone from the phone (app updated or swiped away), "
                     f"starting it again")
            return self._start(user, u, st, D, cs, now, digest)
        if not acts:
            return True                                  # the phone hasn't sent its update token yet
        if done:
            body = {"aps": {"timestamp": int(now), "event": "end", "content-state": cs,
                            "dismissal-date": int(now + END_AFTER_S)}}
            self._push(user, acts, body, 10)
            st["phase"] = "ended"
            self.log(f"live activity for {user or 'owner'}: ended ({cs['me']}–{cs['op']})")
            return True
        if digest == st.get("last") and not alert and now - st.get("last_at", 0) < STALE_S - 120:
            return True
        aps = {"timestamp": int(now), "event": "update", "content-state": cs, "stale-date": int(now + STALE_S)}
        if alert:
            aps["alert"] = alert
        self._push(user, acts, {"aps": aps}, 10 if alert else 5)
        st.update(last=digest, last_at=now, cs=cs)
        return True

    @staticmethod
    def _gone(u, st, acts, now):
        """True when the phone's activity has ended without us (an app update ends every Live Activity; so does a
        swipe). Every launch the app re-sends its start token and, for each activity still running, that activity's
        update token within a second or two. A launch after we started with no update token alongside it means
        nothing is running. At most twice a night, so a phone that won't show it isn't pushed forever."""
        launch = max([t.get("at", 0) for t in (u.get("start") or {}).values()] or [0])
        if st.get("restarts", 0) >= 2 or launch < st.get("started_at", 0) + 30 or now - launch < RELAUNCH_S:
            return False
        return not any(a.get("at", 0) >= launch - RELAUNCH_S for _, a in acts)

    def status(self, user, now=None):
        """Settings > Live Activity: is it on, has this phone handed us a token, and tonight's state.
        state: "off", "setup" (no token from an iPhone yet), "none" (nobody playing tonight), "soon" (starts at `at`),
        "live" (running), "done" (tonight is over)."""
        now = self.now() if now is None else now
        now_ms = int(now * 1000)
        u = _read(self.tokens_f, {}).get(user or "") or {}
        st = _read(self.state_f, {}).get(user or "") or {}
        on = not u.get("off")
        out = {"on": on, "phone": bool(u.get("start")), "state": "none", "at": None}
        if not on:
            out["state"] = "off"
            return out
        if not u.get("start"):
            out["state"] = "setup"
            return out
        found, team = self._team(user, u)
        D = self.load_data(team) if found else None
        if D and ((D.get("matchup") or {}).get("cats") or (D.get("sb") or {}).get("cat")):
            out["state"] = "cats"                 # categories leagues: the live matchup is points only for now
            return out
        first = window(D, now_ms) if D else None
        today = st.get("day") == et_date(now_ms)
        if today and st.get("phase") == "started":
            out["state"] = "live"
        elif today and st.get("phase") == "ended":
            out["state"] = "done"
        elif first is not None:
            out.update(state="soon" if now_ms < first - LEAD_S * 1000 else "live", at=first - LEAD_S * 1000)
        return out

    def set_on(self, user, on):
        """Settings > Live Activity switch. Off also ends tonight's activity on the next pass."""
        with self.lock:
            all_ = _read(self.tokens_f, {})
            u = all_.setdefault(user or "", {"start": {}, "acts": {}})
            if on:
                u.pop("off", None)
            else:
                u["off"] = 1
            _write(self.tokens_f, all_)
        if on:
            self.again.add(user or "")
        return True

    def restart(self, user):
        """Settings > Live Activity > Start now: start it again on the next pass (tonight's goals aren't replayed)."""
        self.again.add(user or "")
        return True

    def _start(self, user, u, st, D, cs, now, digest):
        starts = u.get("start") or {}
        if not starts:
            if not st.get("said_no_start"):
                st["said_no_start"] = 1
                self.log(f"live activity for {user or 'owner'}: no start token from the phone yet (iOS 17.2+ app)")
                return True
            return False
        names = [p["n"] for p in cs["pl"]]
        body = {"aps": {"timestamp": int(now), "event": "start", "content-state": cs,
                        "attributes-type": "RyftMatchAttributes", "attributes": attributes(D),
                        "alert": {"title": "Your night is on",
                                  "body": (", ".join(names[:2]) + (f" +{len(names) - 2} more" if len(names) > 2 else "")
                                           + " play tonight") if names else "Your matchup is live"},
                        "stale-date": int(now + STALE_S), "input-push-token": 1}}
        ok = False
        # the newest token only (the phone's current one): an older one from the same phone could start a second copy
        for tok, t in sorted(starts.items(), key=lambda kv: -kv[1].get("at", 0)):
            r = self.send(tok, t.get("env"), body, 10)
            if r.get("ok"):
                ok = True
                break
            elif r.get("dead"):
                self._drop(user, tok)
            else:
                self.log(f"live activity start for {user or 'owner'}: {r.get('code')} {r.get('detail')}")
        if ok:
            st.update(phase="started", started_at=now, last=digest, last_at=now, cs=cs)
            self.log(f"live activity for {user or 'owner'}: started")
        return True

    def _push(self, user, acts, body, prio):
        for aid, a in acts:
            r = self.send(a["tok"], a.get("env"), body, prio)
            if r.get("dead"):
                self._drop(user, a["tok"])
            elif not r.get("ok"):
                self.log(f"live activity update for {user or 'owner'}: {r.get('code')} {r.get('detail')}")
