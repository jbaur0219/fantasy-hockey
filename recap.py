#!/usr/bin/env python3
"""
WEEKLY RECAP (READ-ONLY): the week's final score, its MVP and the move that won it, for a card on Today and a
shareable picture for the group chat.

When it shows: from the moment every game of a matchup is over (the Sunday post-game build) through the first day of
the next matchup (Monday). Then it goes away until the next week ends (user, 2026-12-01: not needed after Monday).

Where the numbers come from:
  - Score and result: ESPN's matchup totals (the same totals ESPN shows). Once the next matchup has started, ESPN's
    final for the week is read again, so a late stat correction is picked up.
  - MVP: ESPN's rosterForMatchupPeriod, each player's points that COUNTED for your team that week (bench points don't
    count). Its entries add up exactly to the team total (checked on the Nov 20 snapshot). Dropped players are in it.
  - The move: of the adds you made that week (record.py's made moves), the player who scored the most points that
    COUNTED for your team, straight from ESPN's rosterForMatchupPeriod (the same number ESPN's box score shows). Never
    the track record's score: that one compares season totals, so it counts games after a later drop and bench games
    (it said Andersson +5.2 when ESPN credited 2.1, week 9). "The move that won it" only when you won and that
    pickup's points are at least the margin; otherwise "Best move". Moves you skipped are never shown here.
  - Pictures: small copies of both logos and the MVP's headshot are put in the data (data: URLs), so the phone can
    draw the share picture without asking another site for them (a picture from another site would block the save).

Saved in history/recaps.json (on the volume), one entry per matchup, so last week's recap survives into Monday even
though ESPN only sends per-player matchup points for the current week. Never fails the build.

  {"mp": 9, "dates": ["2026-11-23", "2026-11-29"], "res": "W" | "L" | "T", "final": true,
   "me": {"id", "name", "pts"}, "op": {"id", "name", "pts"},
   "mvp": {"id", "n", "pos", "tm", "pts"} | None,
   "mv": {"add": {...}, "drop": {...}, "pts", "won": bool} | None, "mvn": moves made, "mvt": their points,
   "img": {"me": data url, "op": data url, "mvp": data url}}     (each picture optional)
"""
import base64
import io
import json
from pathlib import Path

import analyze as A
import dashboard as D

FILE = Path(__file__).with_name("history") / "recaps.json"
SHOW_DAYS = 1                                    # Monday of the next matchup only


def _load():
    try:
        return json.loads(FILE.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _save(store):
    try:
        FILE.parent.mkdir(exist_ok=True)
        keep = dict(sorted(store.items(), key=lambda kv: int(kv[0]))[-30:])
        FILE.write_text(json.dumps(keep, indent=1), encoding="utf-8")
    except Exception as e:
        print(f"  recap not saved ({type(e).__name__}: {e})")


def _r1(x):
    return round(float(x or 0), 1)


def _mine(league, mp, me):
    """(your side, their side, matchup) of matchup mp, or None."""
    for m in league.get("schedule") or []:
        if m.get("matchupPeriodId") != mp or not m.get("home") or not m.get("away"):
            continue
        h, a = m["home"], m["away"]
        if h.get("teamId") == me:
            return h, a, m
        if a.get("teamId") == me:
            return a, h, m
    return None


def _result(mine, theirs, m):
    w = m.get("winner")
    if w in ("HOME", "AWAY"):
        home_me = (m.get("home") or {}).get("teamId") == mine.get("teamId")
        return "W" if (w == "HOME") == home_me else "L"
    if w == "TIE":
        return "T"
    a, b = D.side_points(mine), D.side_points(theirs)
    return "W" if a > b else "L" if b > a else "T"


def _top(side, season, abbr, n=2):
    """A side's players whose points counted most for the week, best first, from ESPN's per-matchup totals."""
    got = []
    for e in ((side.get("rosterForMatchupPeriod") or {}).get("entries") or []):
        pe = e.get("playerPoolEntry") or {}
        pts = pe.get("appliedStatTotal")
        pl = pe.get("player") or {}
        if pts is not None and pl:
            got.append((pts, pl))
    got.sort(key=lambda x: -x[0])
    out = []
    for pts, pl in got[:n]:
        q = A.parse_player(pl, season)
        out.append({"id": pl.get("id"), "n": q.get("name") or pl.get("fullName", "?"), "pos": q.get("pos", ""),
                    "tm": abbr.get(q.get("team_id"), ""), "pts": _r1(pts)})
    return out


def _counted(side):
    """{player id (str): points that counted for this side this week}, or None when ESPN didn't send them."""
    ent = (side.get("rosterForMatchupPeriod") or {}).get("entries")
    if not ent:
        return None
    out = {}
    for e in ent:
        pe = e.get("playerPoolEntry") or {}
        pid = (pe.get("player") or {}).get("id") or e.get("playerId")
        if pid is not None and pe.get("appliedStatTotal") is not None:
            out[str(pid)] = _r1(pe["appliedStatTotal"])
    return out


def _goalies(side, season):
    """(points your goalies counted for the week, how many goalies), from ESPN's per-matchup totals."""
    tot, n = 0.0, 0
    for e in ((side.get("rosterForMatchupPeriod") or {}).get("entries") or []):
        pe = e.get("playerPoolEntry") or {}
        pl = pe.get("player") or {}
        if pe.get("appliedStatTotal") is None or not pl:
            continue
        if A.parse_player(pl, season).get("pos") == "G":
            tot += float(pe["appliedStatTotal"])
            n += 1
    return _r1(tot), n


def _mvp(side, season, abbr):
    t = _top(side, season, abbr, 1)
    return t[0] if t else None


def _moves(mp, rows, margin, res, cnt):
    """(best pickup, adds made, points those adds counted for you). Points come from ESPN's counted totals (cnt); a
    player you added who never counted for you scored 0. Without cnt there is no honest number, so no move is shown."""
    made, seen = [], set()
    for r in rows or []:
        aid = str((r.get("add") or {}).get("id"))
        if r.get("mp") == mp and r.get("result") == "done" and aid not in seen:
            seen.add(aid)
            made.append(r)
    if not made or cnt is None:
        return None, 0, 0.0
    pts = lambda r: float(cnt.get(str(r["add"].get("id")), 0.0))
    tot = _r1(sum(pts(r) for r in made))
    best = max(made, key=pts)
    mv = None
    if pts(best) > 0:
        mv = {"add": {k: best["add"].get(k) for k in ("id", "n", "pos", "tm")},
              "drop": {k: best["drop"].get(k) for k in ("id", "n", "pos", "tm")},
              "pts": _r1(pts(best)), "won": res == "W" and pts(best) >= margin}
    return mv, len(made), tot


def _days(games, start, length, now_ms):
    try:
        return D.day_clock_games(games, start, length, now_ms)["dates"] or None
    except Exception:
        return None


WD = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]


def _wday(iso, i):
    from datetime import date
    try:
        return WD[date.fromisoformat(iso).weekday()]
    except Exception:
        return f"day {i + 1}"


def _flow(mine, theirs, start, end, days):
    """How the week went: the biggest hole you were in after a day, lead changes, your best day."""
    a_by, b_by = mine.get("pointsByScoringPeriod") or {}, theirs.get("pointsByScoringPeriod") or {}
    ca = cb = 0.0
    worst, worst_i, best, best_i, lead, changes = 0.0, None, None, None, 0, 0
    for i, sp in enumerate(range(start, end + 1)):
        da, db = float(a_by.get(str(sp)) or 0), float(b_by.get(str(sp)) or 0)
        if str(sp) not in a_by and str(sp) not in b_by:
            continue
        ca, cb = ca + da, cb + db
        if best is None or da > best:
            best, best_i = da, i
        if cb - ca > worst:
            worst, worst_i = cb - ca, i
        now = 1 if ca > cb else -1 if cb > ca else 0
        if now and lead and now != lead:
            changes += 1
        if now:
            lead = now
    lab = lambda i: _wday(days[i], i) if days and i is not None and i < len(days) else (f"day {i + 1}" if i is not None else None)
    return {"down": _r1(worst), "down_d": lab(worst_i), "chg": changes,
            "best": _r1(best) if best is not None else None, "best_d": lab(best_i)}


def _team_names(league):
    out = {}
    for t in league.get("teams") or []:
        nm = t.get("name") or " ".join(x for x in (t.get("location"), t.get("nickname")) if x) or t.get("abbrev")
        if t.get("id") is not None and nm:
            out[t["id"]] = nm.strip()
    return out


def _season(league, mp, me, op):
    """Record and place after week mp, place before it, streak, and this season's meetings with this opponent."""
    rec, pf = {}, {}
    games = []
    for m in league.get("schedule") or []:
        k = m.get("matchupPeriodId")
        if not k or k > mp or not m.get("home") or not m.get("away"):
            continue
        h, a = m["home"], m["away"]
        hs, as_ = D.side_points(h), D.side_points(a)
        w = m.get("winner")
        if w not in ("HOME", "AWAY", "TIE"):
            if k < mp or k == mp:
                w = "HOME" if hs > as_ else "AWAY" if as_ > hs else "TIE"
        games.append((k, h.get("teamId"), a.get("teamId"), hs, as_, w))
    def table(upto):
        t = {}
        for k, h, a, hs, as_, w in games:
            if k > upto:
                continue
            for tid, pts, won in ((h, hs, w == "HOME"), (a, as_, w == "AWAY")):
                r = t.setdefault(tid, [0, 0, 0, 0.0])
                r[3] += pts
                if w == "TIE":
                    r[2] += 1
                elif won:
                    r[0] += 1
                else:
                    r[1] += 1
        order = sorted(t, key=lambda x: (-(t[x][0] + .5 * t[x][2]) / max(1, sum(t[x][:3])), -t[x][3]))
        return t, order
    t, order = table(mp)
    out = {}
    if me in t:
        w, l, ti, _ = t[me]
        out["rec"] = f"{w}-{l}-{ti}"
        out["place"] = order.index(me) + 1
        out["teams"] = len(order)
        if mp > 1:
            t0, o0 = table(mp - 1)
            if me in o0:
                out["was"] = o0.index(me) + 1
    res = []
    for k, h, a, hs, as_, w in sorted(games):
        if me in (h, a):
            res.append("T" if w == "TIE" else "W" if (w == "HOME") == (h == me) else "L")
    n = 0
    for r in reversed(res):
        if r != res[-1]:
            break
        n += 1
    out["streak"] = [res[-1], n] if res else None
    h2h, h2h_before = [0, 0], [0, 0]
    for k, h, a, hs, as_, w in games:
        if {h, a} == {me, op} and w != "TIE":
            i = 0 if (w == "HOME") == (h == me) else 1
            h2h[i] += 1
            if k < mp:
                h2h_before[i] += 1
    out["h2h"] = h2h
    out["h2h0"] = h2h_before
    # for the week-result moment: what came before this week, for you and for them, and the league's other streaks
    seqs = {}
    for k, h, a, hs, as_, w in sorted(games):
        for tid, won in ((h, w == "HOME"), (a, w == "AWAY")):
            seqs.setdefault(tid, []).append((k, "T" if w == "TIE" else "W" if won else "L"))
    def streak(seq):
        if not seq:
            return None
        n = 0
        for r in reversed(seq):
            if r != seq[-1]:
                break
            n += 1
        return [seq[-1], n]
    mine_before = [r for k, r in seqs.get(me, []) if k < mp]
    out["prev"] = mine_before[-1] if mine_before else None
    out["pstreak"] = streak(mine_before)
    out["ostreak"] = streak([r for k, r in seqs.get(op, []) if k < mp])
    others = [streak([r for k, r in s]) for tid, s in seqs.items() if tid != me]
    out["lead_w"] = max([s[1] for s in others if s and s[0] == "W"] or [0])
    mine_pts = [(hs if h == me else as_) for k, h, a, hs, as_, w in games if me in (h, a) and k < mp]
    out["hi0"] = _r1(max(mine_pts)) if mine_pts else None
    return out


def _week_rank(league, mp, me):
    scores = []
    for m in league.get("schedule") or []:
        if m.get("matchupPeriodId") == mp and m.get("home") and m.get("away"):
            for sd in (m["home"], m["away"]):
                scores.append((D.side_points(sd), sd.get("teamId")))
    scores.sort(key=lambda x: -x[0])
    for i, (p, tid) in enumerate(scores):
        if tid == me:
            return {"rank": i + 1, "of": len(scores), "hi": _r1(scores[0][0]), "hi_t": scores[0][1],
                    "beat": sum(1 for q, t in scores if t != me and q < p)}   # teams your score would have beaten
    return None


def _next_opp(league, mp, me, names):
    """Who you play in matchup mp + 1, with their record, or None."""
    got = _mine(league, mp + 1, me)
    if not got:
        return None
    op = got[1].get("teamId")
    rec = None
    for t in league.get("teams") or []:
        if t.get("id") == op:
            o = ((t.get("record") or {}).get("overall") or {})
            if o.get("wins") is not None:
                rec = f"{o.get('wins', 0)}-{o.get('losses', 0)}-{o.get('ties', 0)}"
    return {"id": op, "name": names.get(op), "rec": rec}


def _ord(n):
    return f"{n}{'th' if 10 <= n % 100 <= 20 else {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th')}"


def _pick(opts, seed):
    return opts[seed % len(opts)]


def _last(n):
    w = str(n or "").split()
    return " ".join(w[1:]) if len(w) > 1 else (n or "")


def _mg(m):
    """A margin the way people say it: whole points from 10 up ("a 35-point win"), one decimal below."""
    return f"{round(m)}" if m >= 10 else f"{m:.1f}"


def voice(rc):
    """The headline, a short story and up to four facts. Written like a sharp beat writer: every line is a specific
    fact from the week (who, how many, which day), never a generic verb ("buries", "takes care of business") and
    never a joke (user, 2026-12-01: "Your team buries your opponent" was "so bland", but not cheesy either).
    The scoreboard above already says who won and by how much, so the headline says WHY."""
    op = rc["op"].get("name") or "your opponent"
    a, b = rc["me"]["pts"], rc["op"]["pts"]
    m = round(abs(a - b), 1)
    res, fl, ss, wk = rc["res"], rc.get("flow") or {}, rc.get("season") or {}, rc.get("wk") or {}
    top, otop = rc.get("top") or [], rc.get("otop")
    og, ogn = (rc.get("og") or [None, 0])
    pl, was = ss.get("place"), ss.get("was")
    used = set()

    if res == "W":
        if fl.get("down", 0) >= 8 and fl.get("down_d"):
            hl = f"Down {fl['down']} after {fl['down_d']}, won by {m}"
            used.add("down")
        elif wk.get("rank") == 1 and (wk.get("of") or 0) > 2:
            hl = f"League-high {a} in a {_mg(m)}-point win over {op}"
        elif top:
            hl = f"{_last(top[0]['n'])}'s {top[0]['pts']} led a {_mg(m)}-point win over {op}"
            used.add("top")
        else:
            hl = f"A {_mg(m)}-point win over {op}"
    elif res == "L":
        if otop and m < 4:
            hl = f"Lost by {m}; {_last(otop['n'])}'s {otop['pts']} was the difference"
            used.add("otop")
        elif otop:
            hl = f"{_last(otop['n'])}'s {otop['pts']} carried {op}"
            used.add("otop")
        else:
            hl = f"Lost to {op} by {m}"
    else:
        hl = f"Tied with {op} at {a}"
    if res == "W" and pl and was and pl < was:
        hl += f", now {_ord(pl)}"
    hl = hl[0].upper() + hl[1:]

    lines = []
    if ogn and og is not None and og <= -3 and res == "W":
        lines.append(f"{op}'s goalies finished at {og:+.1f} for the week.")
    if fl.get("chg", 0) >= 2:
        lines.append(f"The lead changed hands {fl['chg']} times.")
    if len(top) >= 2 and "top" not in used:
        lines.append(f"{_last(top[0]['n'])} ({top[0]['pts']}) and {_last(top[1]['n'])} ({top[1]['pts']}) scored the most for you.")
    elif len(top) >= 2:
        lines.append(f"{_last(top[1]['n'])} added {top[1]['pts']}.")
    if res == "L" and otop and "otop" not in used:
        lines.append(f"{otop['n']} ({otop['pts']}) scored the most for {op}.")
    if fl.get("best") is not None and fl.get("best_d") and len(lines) < 2:
        lines.append(f"Your best day was {fl['best_d']} ({fl['best']}).")
    story = " ".join(lines[:2])

    facts = []
    if ss.get("rec"):
        mv_pl = ""
        if pl and was and pl != was:
            mv_pl = f" {'▲' if pl < was else '▼'}{abs(was - pl)}"
        facts.append(f"{ss['rec']} · {_ord(pl)}{mv_pl}" if pl else ss["rec"])
    st = ss.get("streak")
    if st and st[1] >= 2 and st[0] != "T":
        facts.append(f"{st[1]} straight {'wins' if st[0] == 'W' else 'losses'}")
    if wk.get("rank") and 1 < wk["rank"] <= 3:
        facts.append(f"{_ord(wk['rank'])}-highest score this week")
    h = ss.get("h2h") or [0, 0]
    if sum(h) >= 2:
        facts.append(f"{h[0]}-{h[1]} vs them this season")
    return {"hl": hl, "story": story, "facts": facts[:4]}


NUM = {2: "Two", 3: "Three", 4: "Four", 5: "Five", 6: "Six", 7: "Seven", 8: "Eight", 9: "Nine", 10: "Ten"}


def moment(rc):
    """The full-screen moment the app shows the first time you open it after a week ends (user, 2026-12-06: "something
    fun celebratory should pop up... and the opposite when you lose. And it should be dynamic and personalized").

    It picks the ONE best story of your week, in order of how rare it is: a move into first place, a win streak, a
    comeback, payback on a team that beat you, ending their streak, a bounce back, a photo finish, a season high... and
    for a loss: a heartbreaker, a score that beat most of the league, a streak ending, a losing skid. The title has
    personality; the line under it is always real numbers from the week (who, how many, which day). Nothing invented,
    no jokes at your expense. The wording for each story rotates by week so it doesn't read the same twice.
      {"mp", "res", "story", "ic", "kick", "title", "line", "chips": [...], "nx": next opponent | None}"""
    op = rc["op"].get("name") or "your opponent"
    a, b = rc["me"]["pts"], rc["op"]["pts"]
    m = round(abs(a - b), 1)
    res, fl, ss, wk = rc["res"], rc.get("flow") or {}, rc.get("season") or {}, rc.get("wk") or {}
    top, otop, mv = rc.get("top") or [], rc.get("otop"), rc.get("mv")
    pl, was, st, ps, os_ = ss.get("place"), ss.get("was"), ss.get("streak"), ss.get("pstreak"), ss.get("ostreak")
    seed = int(rc.get("mp") or 0)
    pick = lambda *o: _pick(o, seed)
    mvp = top[0] if top else None
    led = f"{_last(mvp['n'])} led you with {mvp['pts']}." if mvp else ""
    h0 = ss.get("h2h0") or [0, 0]
    story = ic = title = line = None

    if res == "W":
        n = st[1] if st and st[0] == "W" else 1
        if pl == 1 and was and was > 1:
            story, ic = "first", "crown"
            title = pick("First place.", "Top of the league.", "Nobody above you.")
            line = f"The {_mg(m)}-point win over {op} moves you from {_ord(was)} to 1st at {ss.get('rec')}."
        elif n >= 3:
            story, ic = "streak", "flame"
            title = pick(f"{NUM.get(n, n)} straight.", f"{NUM.get(n, n)} in a row.", f"Win number {n} in a row.")
            if n > (ss.get("lead_w") or 0):
                line = f"The longest win streak going in the league. This week: {a} to {b} over {op}."
            else:
                line = f"{n} straight wins, the latest {a} to {b} over {op}. {led}".strip()
        elif fl.get("down", 0) >= 8 and fl.get("down_d"):
            story, ic = "comeback", "rise"
            title = pick("Comeback complete.", "Down, not out.", "What a turnaround.")
            line = f"You were down {fl['down']} after {fl['down_d']} and won by {m}."
            if fl.get("best_d") and fl.get("best") is not None:
                line += f" Your best day was {fl['best_d']} ({fl['best']})."
        elif h0[1] > h0[0]:
            story, ic = "payback", "target"
            title = pick("Payback.", "Revenge, served.", "Got 'em back.")
            line = (f"{op} beat you earlier this season. This time you won by {m}." if h0[1] == 1 else
                    f"{op} had beaten you {h0[1]} times. This time you won by {m}.")
        elif os_ and os_[0] == "W" and os_[1] >= 3:
            story, ic = "breaker", "bolt"
            title = pick("Streak snapped.", "Their run is over.", "You stopped them.")
            line = f"{op} came in on a {os_[1]}-game win streak. You ended it, {a} to {b}."
        elif ss.get("prev") == "L":
            story, ic = "bounce", "rise"
            title = pick("Right back at it.", "Bounced back.", "That's more like it.")
            line = f"One week after a loss, a {_mg(m)}-point win over {op}. {led}".strip()
        elif m < 2:
            story, ic = "close", "target"
            title = pick("By a hair.", "Photo finish.", "Every point mattered.")
            line = f"Won by {m}."
            if mv and mv.get("won"):
                line += f" {_last(mv['add']['n'])}'s {mv['pts']} off the wire was more than that."
            elif mvp:
                line += f" {_last(mvp['n'])}'s {mvp['pts']} made the difference."
        elif ss.get("hi0") is not None and a > ss["hi0"] and seed > 2:
            story, ic = "best", "trophy"
            title = pick("Best week yet.", "New season high.", "Your biggest week.")
            line = f"{a} is your highest score this season" + (", and the most in the league this week." if wk.get("rank") == 1 else ".")
        elif wk.get("rank") == 1 and (wk.get("of") or 0) > 2:
            story, ic = "league", "trophy"
            title = pick("Top score in the league.", "Best in the league.", "Nobody scored more.")
            line = f"{a} beat every team this week. {led}".strip()
        elif m >= 30:
            story, ic = "blowout", "bolt"
            title = pick("Statement week.", "Not close.", "Total control.")
            line = f"A {_mg(m)}-point win over {op}. {led}".strip()
        elif mv and mv.get("won"):
            story, ic = "pickup", "swap"
            title = pick("The pickup paid off.", "Smart move.", "Waiver wire win.")
            line = f"{_last(mv['add']['n'])} scored {mv['pts']} for you, more than the {m}-point margin."
        else:
            story, ic = "win", "check"
            title = pick("Win secured.", "Another W.", "Job done.")
            line = (f"{_last(mvp['n'])}'s {mvp['pts']} led a {_mg(m)}-point win over {op}." if mvp
                    else f"A {_mg(m)}-point win over {op}.")
    elif res == "L":
        n = st[1] if st and st[0] == "L" else 1
        beat, of = wk.get("beat"), wk.get("of") or 0
        if m < 2:
            story, ic = "heartbreak", "heart"
            title = pick("So close.", "That one stings.", "Inches away.")
            line = f"Lost by {m}." + (f" {_last(otop['n'])}'s {otop['pts']} for {op} was the difference." if otop else "")
        elif beat and of > 3 and beat >= (of - 1) * 0.6:
            story, ic = "unlucky", "dice"
            title = pick("Wrong week to draw them.", "Bad luck draw.", "Unlucky matchup.")
            line = f"Your {a} would have beaten {beat} of the other {of - 1} teams this week. {op} put up {b}."
        elif ps and ps[0] == "W" and ps[1] >= 2:
            story, ic = "ended", "flame"
            title = pick(f"The run stops at {ps[1]}.", f"{NUM.get(ps[1], ps[1])} straight, then this.", "Streak over.")
            line = f"{op} won {b} to {a}." + (f" You're still {_ord(pl)} at {ss.get('rec')}." if pl else "")
        elif n >= 2:
            story, ic = "skid", "rise"
            title = pick("Time to flip it.", "Turn the page.", "Reset week.")
            line = f"{NUM.get(n, n)} straight losses, {ss.get('rec')} now." + (f" Still {_ord(pl)}." if pl else "")
        elif otop and otop.get("pts", 0) >= 20:
            story, ic = "hot", "flame"
            title = pick("They caught fire.", "Ran into a hot one.", "Tip your cap.")
            line = f"{otop['n']} scored {otop['pts']} for {op}, who won {b} to {a}."
        else:
            story, ic = "loss", "rain"
            title = pick("Not this week.", "Shake it off.", "On to the next.")
            line = f"Lost to {op} by {m}. {led}".strip()
    else:
        story, ic = "tie", "scale"
        title = pick("Dead even.", "All square.", "Nobody blinked.")
        line = f"{a} apiece with {op}."

    chips = []
    if ss.get("rec"):
        chips.append(f"{ss['rec']} · {_ord(pl)}" + (f" {'▲' if pl < was else '▼'}{abs(was - pl)}" if pl and was and pl != was else "")
                     if pl else ss["rec"])
    if st and st[1] >= 2 and st[0] == "W" and story != "streak":
        chips.append(f"{st[1]} straight wins")
    if mvp and story not in ("win",):
        chips.append(f"MVP {_last(mvp['n'])} {mvp['pts']}")
    return {"mp": rc.get("mp"), "res": res, "me": rc["me"].get("id"), "op": rc["op"].get("id"), "a": a, "b": b,
            "story": story, "ic": ic, "kick": f"Week {rc.get('mp')} final",
            "title": title, "line": line, "chips": chips[:3], "nx": rc.get("nx")}


def _pic(url, size, get=None):
    """A small copy of a picture as a data: URL (SVG logos are passed through as they are), or None."""
    if not url:
        return None
    try:
        import requests
        r = (get or requests.get)(url, timeout=6)
        if r.status_code != 200 or not r.content:
            return None
        body, ct = r.content, (r.headers.get("content-type") or "").lower()
        if "svg" in ct or url.lower().split("?")[0].endswith(".svg"):
            return "data:image/svg+xml;base64," + base64.b64encode(body).decode() if len(body) < 80000 else None
        from PIL import Image
        im = Image.open(io.BytesIO(body)).convert("RGBA")
        im.thumbnail(size)
        out = io.BytesIO()
        im.save(out, "WEBP", quality=82)
        return "data:image/webp;base64," + base64.b64encode(out.getvalue()).decode()
    except Exception:
        return None


def headshot_url(pid):
    return f"https://a.espncdn.com/combiner/i?img=/i/headshots/nhl/players/full/{pid}.png&w=300&h=218&scale=crop"


def make(league, mp, me, season, abbr, games, now_ms, rows, logos, final, get=None, names=None):
    """The recap of matchup mp read out of one ESPN league answer, or None when it can't be read."""
    got = _mine(league, mp, me)
    if not got:
        return None
    mine, theirs, m = got
    res = _result(mine, theirs, m)
    a, b = _r1(D.side_points(mine)), _r1(D.side_points(theirs))
    start, end = D.matchup_periods(m, mp, D.matchup_length(league, mp))
    cnt = _counted(mine)
    mv, n, tot = _moves(mp, rows, abs(a - b), res, cnt)
    days = _days(games, start, end - start + 1, now_ms)
    names = {**(names or {}), **_team_names(league)}    # this answer may lack team names (Monday's re-read does)
    op = theirs.get("teamId")
    top = _top(mine, season, abbr, 2)
    otop = _top(theirs, season, abbr, 1)
    out = {"mp": mp, "dates": [days[0], days[-1]] if days else None, "res": res, "final": bool(final),
           "me": {"id": me, "pts": a, "name": names.get(me)}, "op": {"id": op, "pts": b, "name": names.get(op)},
           "mvp": top[0] if top else None, "top": top, "otop": otop[0] if otop else None,
           "mv": mv, "mvn": n, "mvt": tot, "cnt": cnt, "og": list(_goalies(theirs, season)) if cnt is not None else None,
           "flow": _flow(mine, theirs, start, end, days), "season": _season(league, mp, me, op),
           "wk": _week_rank(league, mp, me), "nx": _next_opp(league, mp, me, names)}
    out.update(voice(out))
    img = {}
    for k, tid in (("me", me), ("op", theirs.get("teamId"))):
        p = _pic(logos.get(tid), (160, 160), get)
        if p:
            img[k] = p
    if out["mvp"]:
        p = _pic(headshot_url(out["mvp"]["id"]), (300, 218), get)
        if p:
            img["mvp"] = p
    out["img"] = img
    return out


MOMENT_DAYS = 2                                  # the week-result moment: Sunday night through Tuesday


def moment_now(rc, sb):
    """The week-result moment to offer right now, or None. It rides on the recap while that shows (Sunday night and
    Monday) and on the saved copy of last week's recap on Tuesday, so opening the app for the first time on Tuesday
    still gets it. The phone shows it once per week (it remembers which week it showed)."""
    try:
        if not rc and sb and sb.get("mp") and sb["mp"] > 1 and not sb.get("done") and sb.get("today", 99) < MOMENT_DAYS:
            rc = _load().get(str(sb["mp"] - 1))
            if rc:
                rc = dict(rc, **voice(rc))
        return moment(rc) if rc and rc.get("me") and rc.get("op") else None
    except Exception as e:
        print(f"  week moment skipped ({type(e).__name__}: {e})")
        return None


def build(cfg, league, sb, data, now_ms, rows, teams, fetch=None, get=None, write=True):
    """The recap to show right now, or None. sb is the league scoreboard (scoreboard.build) for this matchup."""
    if not sb:
        return None
    me, season = cfg["team"], cfg["season"]
    abbr, games = D.schedule_maps(data["schedules"])
    logos = {t.get("id"): t.get("logo") for t in teams or []}
    cur = sb.get("mp")
    names = _team_names(league)                      # this build's league answer has every team's name
    store = _load()
    rc = None
    if sb.get("done"):                               # every game this week is over: this week's recap, live from ESPN
        rc = make(league, cur, me, season, abbr, games, now_ms, rows, logos, final=False, get=get, names=names)
        if rc and write:
            store[str(cur)] = rc
            _save(store)
    elif sb.get("today", 99) < SHOW_DAYS and cur and cur > 1:
        prev = cur - 1
        rc = store.get(str(prev))
        if not (rc and rc.get("final")):
            fresh = None
            try:                                         # ESPN's final for last week, read as of its last day
                fetch = fetch or A.espn_get
                base = (f"https://lm-api-reads.fantasy.espn.com/apis/v3/games/fhl/seasons/{season}/segments/0/"
                        f"leagues/{cfg['league']}")
                js = fetch(base, cfg["cookies"], params=[("view", "mMatchup"), ("view", "mMatchupScore"),
                                                         ("view", "mSettings"), ("scoringPeriodId", sb["sp0"] - 1)])
                fresh = make(js, prev, me, season, abbr, games, now_ms, rows, logos, final=True, get=get, names=names)
                if fresh and not fresh.get("mvp") and rc and rc.get("mvp"):
                    fresh["mvp"] = rc["mvp"]             # ESPN left out last week's players: keep Sunday's MVP
                    if (rc.get("img") or {}).get("mvp"):
                        fresh["img"]["mvp"] = rc["img"]["mvp"]
                if fresh and rc:                         # same for the other per-player numbers Sunday saved
                    for k in ("top", "otop", "cnt", "og"):
                        if not fresh.get(k) and rc.get(k):
                            fresh[k] = rc[k]
            except (Exception, SystemExit) as e:
                print(f"  last week's final not read ({type(e).__name__}: {e})")
            if fresh:
                rc = fresh
                if write:
                    store[str(prev)] = rc
                    _save(store)
            elif rc:                                 # couldn't read ESPN: Sunday's copy, with this answer's final score
                got = _mine(league, prev, me)
                if got:
                    rc = dict(rc, res=_result(*got), me=dict(rc["me"], pts=_r1(D.side_points(got[0]))),
                              op=dict(rc["op"], pts=_r1(D.side_points(got[1]))))
                    if rc.get("mv"):                 # the margin may have moved with the final score
                        rc["mv"] = dict(rc["mv"], won=rc["res"] == "W" and rc["mv"]["pts"] >= abs(rc["me"]["pts"] - rc["op"]["pts"]))
    if rc:                                           # the track record may have moved since the recap was saved
        mv2, n2, t2 = _moves(rc["mp"], rows, abs(rc["me"]["pts"] - rc["op"]["pts"]), rc["res"], rc.get("cnt"))
        rc = dict(rc, mv=mv2, mvn=n2, mvt=t2)
        for side in ("me", "op"):                    # a copy saved without team names gets them back
            if not rc[side].get("name") and names.get(rc[side].get("id")):
                rc = dict(rc, **{side: dict(rc[side], name=names[rc[side]["id"]])})
        try:
            rc = dict(rc, **voice(rc))
        except Exception as e:
            print(f"  recap words skipped ({type(e).__name__}: {e})")
    return rc
