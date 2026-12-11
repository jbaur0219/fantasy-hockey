#!/usr/bin/env python3
"""
CATEGORIES AND ROTO LEAGUES (READ-ONLY): projections and odds for leagues that are not scored in points.

Head-to-head categories: each week you win or lose every category (goals, hits, save %...) against one opponent.
  ESPN H2H_CATEGORY counts every category as a win or loss in the standings ("each"); H2H_MOST_CATEGORIES gives one
  win to whoever takes more categories ("most"). Yahoo's "head" / "headone" are the same two.
Roto: every team is ranked in every category over the whole season; rank points add up ("roto").

What this module works out (points leagues never call it, so their advice is untouched)
  rates      every player's expected amount of each category per game (per start for goalies): his season line
             blended with ESPN's projection the same way the points outlook is (analyze.parse_player), nudged a
             little toward the last 15 days. Ratio categories (save %, GAA) keep their parts (saves and shots,
             goals against and games) so they can be added up across players correctly.
  week       both teams' expected total in every category at the end of the matchup: what they have now plus the
             rest of the week from each day's likely lineup, with a spread (how much it could swing).
  odds       each category's chance of going your way, the projected category score ("6-4"), and the chance to win
             the matchup (the exact spread of how many categories you take, not just the average).
  calls      each category gets a plain call: Safe / Leaning you / Toss-up / Leaning them / Out of reach. The close
             ones are the ones worth chasing; the rest are punted for the week, so no move is spent on them.
  weights    how much one more unit of each category raises your expected result this week (a goal in a goals
             race that's a toss-up is worth far more than a goal in one you've already won). In a "most" league a
             category only counts as much as it can swing the matchup. The advice engine turns a player's per-game
             line into one number with these weights (value_per_game), so every existing tool (moves, streams,
             drops, lineup) chases the categories that are still in play.
  roto       the same for a roto league against every team's season totals: projected end-of-season totals, roto
             points in each category, and the weight of one more unit (how many rank points it is likely to gain).

Category ids are ESPN stat ids (Yahoo stats are translated to them in platforms/yahoo.py).
"""
import math

# ESPN hockey stat ids -> short label. 13 G, 14 A, 29 SOG, 31 HIT, 32 BLK, 22 GWG, 1 W, 4 GA, 3 SA, 6 SV are read
# elsewhere in the app; the rest follow ESPN's stat table (espn_api's hockey STATS_MAP).
LABEL = {"0": "GS", "1": "W", "2": "L", "3": "SA", "4": "GA", "6": "SV", "7": "SO", "9": "OTL", "10": "GAA",
         "11": "SV%", "13": "G", "14": "A", "15": "+/-", "16": "PTS", "17": "PIM", "18": "PPG", "19": "PPA",
         "20": "SHG", "21": "SHA", "22": "GWG", "23": "FOW", "24": "FOL", "28": "HAT", "29": "SOG", "31": "HIT",
         "32": "BLK", "33": "DEF", "35": "STPG", "36": "STPA", "37": "STP", "38": "PPP", "39": "SHP"}
NAME = {"1": "Wins", "2": "Losses", "3": "Shots against", "4": "Goals against", "6": "Saves", "7": "Shutouts",
        "9": "OT losses", "10": "GAA", "11": "Save %", "13": "Goals", "14": "Assists", "15": "Plus/minus",
        "16": "Points", "17": "Penalty minutes", "18": "Power-play goals", "19": "Power-play assists",
        "20": "Short-handed goals", "21": "Short-handed assists", "22": "Game-winning goals", "23": "Faceoffs won",
        "24": "Faceoffs lost", "28": "Hat tricks", "29": "Shots", "31": "Hits", "32": "Blocks",
        "37": "Special-teams points", "38": "Power-play points", "39": "Short-handed points"}
GOALIE = {"0", "1", "2", "3", "4", "6", "7", "9", "10", "11"}
LOWER_BETTER = {"2", "4", "9", "10", "24"}          # used only when the platform doesn't say (ESPN sends isReverseItem)
SV_PCT, GAA, SV, SA, GA = "11", "10", "6", "3", "4"
GAMES = "_g"                                         # games (starts) a goalie's ratio parts are counted over
RATIO = {SV_PCT: (SV, SA), GAA: (GA, GAMES)}
S_GP = "30"                                          # games played (analyze.S_GP)

PRIOR_SK, PRIOR_G = 15, 8        # games of ESPN's projection blended in (same as analyze.GAMES_PRIOR_*)
RECENT_W, RECENT_MIN = 0.2, 4    # last-15-days nudge, once it rests on this many games
DISPERSION = {"17": 3.0, "15": None, "31": 1.6, "32": 1.4}   # game-to-game swing vs a plain count (PIM is lumpy)
PM_VAR = 0.9                     # +/- swing per skater game (its average is near zero, so it gets its own)
SA_PER_START = 28.0              # shots a goalie faces in a start, when nothing better is known
EST_START = 0.6                  # share of goalie spots filled on a day that's already been played (ratio estimate)
SAFE, CLOSE = 0.85, 0.65         # call thresholds: >= SAFE Safe, >= CLOSE Leaning you, else Toss-up (mirrored)


def mode_of(scoring_type):
    """'points' | 'each' | 'most' | 'roto' | 'total' from the platform's scoring type."""
    s = str(scoring_type or "").upper()
    if "MOST" in s or s == "HEADONE":
        return "most"
    if "CATEG" in s or s == "HEAD":
        return "each"
    if "ROTO" in s:
        return "roto"
    if s.startswith("TOTAL") or s == "POINT":
        return "total"
    return "points"


def label(cid):
    return LABEL.get(str(cid), f"Stat {cid}")


def name(cid):
    return NAME.get(str(cid), label(cid))


def needed(cats):
    """Every stat id the rates must carry: the categories plus the parts of ratio categories."""
    out = set()
    for c in cats:
        cid = c["id"]
        out.add(cid)
        out.update(x for x in RATIO.get(cid, ()) if x != GAMES)
    return out


# ------------------------------------------------------------------ per-player rates
def _f(x):
    try:
        return float(x or 0)
    except (TypeError, ValueError):
        return 0.0


def rates(pl, season, group, cats):
    """{stat id: expected amount per game} for one ESPN player record (pl). Goalies: per start."""
    by = {s.get("id"): s for s in pl.get("stats") or []}
    cs = (by.get(f"00{season}") or {}).get("stats") or {}
    ps = (by.get(f"10{season}") or {}).get("stats") or {}
    rs = (by.get(f"02{season}") or {}).get("stats") or {}
    gp, pgp, rgp = _f(cs.get(S_GP)), _f(ps.get(S_GP)), _f(rs.get(S_GP))
    prior = PRIOR_G if group == "G" else PRIOR_SK
    out = {}
    for sid in needed(cats):
        if sid in RATIO or (sid in GOALIE) != (group == "G"):
            continue
        season_r = _f(cs.get(sid)) / gp if gp else None
        proj_r = _f(ps.get(sid)) / pgp if pgp else None
        if season_r is not None and proj_r is not None:
            r = (gp * season_r + prior * proj_r) / (gp + prior)
        else:
            r = season_r if season_r is not None else (proj_r or 0.0)
        if rgp >= RECENT_MIN and group != "G":
            r = (1 - RECENT_W) * r + RECENT_W * (_f(rs.get(sid)) / rgp)
        out[sid] = round(r, 4)
    if group == "G" and any(c["id"] in RATIO for c in cats):
        if SA in needed(cats) and not out.get(SA):
            out[SA] = SA_PER_START
        out.setdefault(SV, round(out.get(SA, SA_PER_START) * 0.9, 4))
    return out


def lines(pl, season, group, cats):
    """Each stat line on its own (season, projected, last 15 days) as per-game rates, for revalue():
    (season, projection, recent, games, projected games, recent games, prior)."""
    by = {s.get("id"): s for s in pl.get("stats") or []}
    res = []
    for key in (f"00{season}", f"10{season}", f"02{season}"):
        st = (by.get(key) or {}).get("stats") or {}
        n = _f(st.get(S_GP))
        res.append(({sid: _f(st.get(sid)) / n for sid in needed(cats) if sid not in RATIO} if n else {}, n))
    (s, gp), (pj, pgp), (rc, rgp) = res
    if group == "G":
        for d in (s, pj, rc):
            if d and not d.get(SA):
                d[SA] = SA_PER_START
                d.setdefault(SV, SA_PER_START * 0.9)
    return s, pj, rc, gp, pgp, rgp, (PRIOR_G if group == "G" else PRIOR_SK)


def contrib(cr, cid, group):
    """What one game (start) of a player with rates cr adds to category cid: (amount, its parts for a ratio)."""
    if cid == SV_PCT:
        return (cr.get(SV, 0.0), cr.get(SA, 0.0)) if group == "G" else (0.0, 0.0)
    if cid == GAA:
        return (cr.get(GA, 0.0), 1.0) if group == "G" else (0.0, 0.0)
    return cr.get(cid, 0.0), None


# ------------------------------------------------------------------ team week projection
def _disp(cid):
    d = DISPERSION.get(cid, 1.2)
    return 1.2 if d is None else d


def generic(cr, cats, group, norm):
    """One rough number per player to pick each day's likely lineup before the matchup is known (equal weights)."""
    v = 0.0
    for c in cats:
        cid = c["id"]
        if (cid in GOALIE) != (group == "G"):
            continue
        a, part = contrib(cr, cid, group)
        if part is not None:
            continue
        n = norm.get(cid) or 1.0
        v += (-a if c.get("rev") else a) / n
    return v


def norms(players, cats):
    """Typical per-game amount of each counting category among the players given (for `generic`)."""
    out = {}
    for c in cats:
        vals = [abs((p.get("cr") or {}).get(c["id"], 0.0)) for p in players if (c["id"] in GOALIE) == (p["grp"] == "G")]
        vals = [v for v in vals if v > 0]
        out[c["id"]] = (sum(vals) / len(vals)) if vals else 1.0
    return out


def team_week(players, day_games, slots, cats, norm, start_prob):
    """Expected rest-of-matchup totals and variances for one team.
    players: page-style records (grp, cr, inj, slot); day_games(p) -> list of day indexes he plays;
    start_prob(p) -> chance a goalie starts a game. Returns {cid: {"mu", "var"}} plus ratio parts."""
    days = {}
    for p in players:
        if p.get("slot") == "IR" or p.get("inj") in ("OUT", "INJURY_RESERVE", "SUSPENSION"):
            continue
        for d in day_games(p):
            days.setdefault(d, []).append(p)
    acc = {c["id"]: {"mu": 0.0, "var": 0.0, "num": 0.0, "den": 0.0} for c in cats}
    for d, ps in days.items():
        key = lambda p: -generic(p.get("cr") or {}, cats, p["grp"], norm)
        fw = sorted([p for p in ps if p["grp"] == "F"], key=key)
        df = sorted([p for p in ps if p["grp"] == "D"], key=key)
        used = [(p, 1.0) for p in fw[:slots["F"]] + df[:slots["D"]]]
        rest = sorted(fw[slots["F"]:] + df[slots["D"]:], key=key)
        used += [(p, 1.0) for p in rest[:slots.get("UTIL", 0)]]
        gk = sorted([p for p in ps if p["grp"] == "G"], key=lambda p: -start_prob(p))[:slots["G"]]
        used += [(p, start_prob(p)) for p in gk]
        for p, w in used:
            cr = p.get("cr") or {}
            for c in cats:
                cid, a = c["id"], acc[c["id"]]
                amt, part = contrib(cr, cid, p["grp"])
                if part is not None:
                    a["num"] += w * amt
                    a["den"] += w * part
                    if cid == GAA:
                        a["var"] += w * max(amt, 0.5) * 1.3
                elif cid == "15":
                    if p["grp"] != "G":
                        a["mu"] += w * amt
                        a["var"] += w * PM_VAR
                else:
                    a["mu"] += w * amt
                    a["var"] += w * max(amt, 0.0) * _disp(cid)
    return acc


# ------------------------------------------------------------------ matchup odds
def phi(z):
    return math.exp(-0.5 * z * z) / math.sqrt(2 * math.pi)


def Phi(z):
    return 0.5 * (1 + math.erf(z / math.sqrt(2)))


def _ratio_now(now, cid, est_den):
    """(numerator, denominator) a ratio category already has: its parts when the platform sent them, else the
    shown value spread over an estimate of the games (starts) or shots behind it."""
    v = now.get(cid)
    if v is None or not est_den:
        return 0.0, 0.0
    if cid == SV_PCT:
        sv, sa = now.get(SV), now.get(SA)
        if sa:
            return float(sv or 0), float(sa)
        return float(v) * est_den * SA_PER_START, est_den * SA_PER_START
    ga = now.get(GA)
    return (float(ga) if ga is not None else float(v) * est_den), est_den


def category_odds(cats, now_me, now_op, rest_me, rest_op, est_starts=(0.0, 0.0)):
    """Per-category final projection and chance of going your way.
    now_*: {cid: value so far}; rest_*: team_week() output; est_starts: goalie starts already played (estimate)."""
    out = []
    for c in cats:
        cid, rev = c["id"], bool(c.get("rev"))
        a, b = rest_me[cid], rest_op[cid]
        if cid in RATIO:
            n1, d1 = _ratio_now(now_me, cid, est_starts[0])
            n2, d2 = _ratio_now(now_op, cid, est_starts[1])
            N1, D1, N2, D2 = n1 + a["num"], d1 + a["den"], n2 + b["num"], d2 + b["den"]
            x = N1 / D1 if D1 else None
            y = N2 / D2 if D2 else None
            if cid == SV_PCT:
                def v_(xx, D, rem):
                    return (xx * (1 - xx) * 1.5 / D) * (rem / D) if D and xx is not None else 0.0
                var = v_(x, D1, a["den"]) + v_(y, D2, b["den"])
            else:
                var = (a["var"] / D1 ** 2 if D1 else 0.0) + (b["var"] / D2 ** 2 if D2 else 0.0)
            ent = {"id": cid, "me": x, "opp": y, "den_me": D1, "den_opp": D2}
            if x is None or y is None:                     # one side has no goalie games: ratio not set
                p = 0.5 if x is None and y is None else (0.0 if x is None else 1.0)
                sd = 0.0
            else:
                diff = (y - x) if rev else (x - y)
                sd = math.sqrt(var)
                p = (1.0 if diff > 0 else 0.0 if diff < 0 else 0.5) if sd < 1e-9 else Phi(diff / sd)
        else:
            x = float(now_me.get(cid) or 0) + a["mu"]
            y = float(now_op.get(cid) or 0) + b["mu"]
            diff = (y - x) if rev else (x - y)
            sd = math.sqrt(a["var"] + b["var"])
            p = (1.0 if diff > 0.25 else 0.0 if diff < -0.25 else 0.5) if sd < 1e-6 else Phi(diff / max(sd, 0.5))
            ent = {"id": cid, "me": x, "opp": y}
        ent.update(p=max(0.0, min(1.0, p)), sd=sd, rev=rev)
        out.append(ent)
    return out


def wins_dist(ps):
    """Chance of taking exactly k categories, k = 0..n (independent categories)."""
    dist = [1.0]
    for p in ps:
        nxt = [0.0] * (len(dist) + 1)
        for k, q in enumerate(dist):
            nxt[k] += q * (1 - p)
            nxt[k + 1] += q * p
        dist = nxt
    return dist


def matchup_win(ps):
    """Chance of taking more categories than the opponent (a tie on categories counts half)."""
    n = len(ps)
    dist = wins_dist(ps)
    return sum(q * (1.0 if 2 * k > n else 0.5 if 2 * k == n else 0.0) for k, q in enumerate(dist))


def pivot(ps, i):
    """How much category i decides the matchup: P(win | i won) - P(win | i lost)."""
    rest = ps[:i] + ps[i + 1:]
    n = len(ps)
    dist = wins_dist(rest)
    on = sum(q * (1.0 if 2 * (k + 1) > n else 0.5 if 2 * (k + 1) == n else 0.0) for k, q in enumerate(dist))
    off = sum(q * (1.0 if 2 * k > n else 0.5 if 2 * k == n else 0.0) for k, q in enumerate(dist))
    return on - off


def call(p):
    if p >= SAFE:
        return "safe"
    if p >= CLOSE:
        return "lean_me"
    if p > 1 - CLOSE:
        return "tossup"
    if p > 1 - SAFE:
        return "lean_them"
    return "lost"


CALL_TEXT = {"safe": "Safe", "lean_me": "Leaning you", "tossup": "Toss-up", "lean_them": "Leaning them",
             "lost": "Out of reach"}


def weights(odds, mode):
    """{cid: value of one more unit of that category to you}: expected categories (each) or matchup wins (most).
    Lower-is-better categories get a negative weight; ratio weights are per unit of the ratio itself."""
    ps = [o["p"] for o in odds]
    out = {}
    for i, o in enumerate(odds):
        if o["sd"] <= 0:
            out[o["id"]] = 0.0
            continue
        z = Phi_inv(o["p"])
        dp = phi(z) / o["sd"]
        if mode == "most":
            dp *= pivot(ps, i)
        out[o["id"]] = -dp if o["rev"] else dp
    return out


def Phi_inv(p):
    p = min(max(p, 1e-6), 1 - 1e-6)
    lo, hi = -8.0, 8.0
    for _ in range(60):
        mid = (lo + hi) / 2
        if Phi(mid) < p:
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2


def value_per_game(cr, group, w, odds_by_id, cats):
    """One game (start) of this player, in the units of `weights` (category wins or matchup wins)."""
    v = 0.0
    for c in cats:
        cid = c["id"]
        wt = w.get(cid) or 0.0
        if not wt:
            continue
        amt, part = contrib(cr, cid, group)
        if part is None:
            v += wt * amt
            continue
        if not part:
            continue
        o = odds_by_id.get(cid) or {}
        cur, den = o.get("me"), o.get("den_me") or 0.0
        if cur is None:                                   # no goalie games yet: his own ratio sets it
            cur = amt / part
        v += wt * (amt - cur * part) / max(den + part, 1.0)
    return v


def summary(odds, mode):
    """The page's category block: score so far isn't here (the platform gives it); this is the projection."""
    ps = [o["p"] for o in odds]
    rows = []
    for o in odds:
        rows.append({"id": o["id"], "l": label(o["id"]), "n": name(o["id"]),
                     "me": _r(o["me"], o["id"]), "opp": _r(o["opp"], o["id"]),
                     "p": round(o["p"], 3), "c": call(o["p"]), "rev": o["rev"]})
    exp_w = sum(ps)
    return {"mode": mode, "cats": rows, "proj_w": round(exp_w, 1), "proj_l": round(len(ps) - exp_w, 1),
            "p_win": round(min(0.99, max(0.01, matchup_win(ps))), 3),
            "chase": [r["id"] for r in rows if r["c"] in ("lean_me", "tossup", "lean_them")],
            "punt": [r["id"] for r in rows if r["c"] == "lost"],
            "safe": [r["id"] for r in rows if r["c"] == "safe"]}


def _r(x, cid):
    if x is None:
        return None
    return round(x, 3) if cid in RATIO else round(x, 1)


# ------------------------------------------------------------------ roto
def roto(cats, totals, my_id, pace_rest, my_rest_var):
    """Roto standings now and projected at season's end, and the weight of one more unit of each category.
    totals: {team id: {cid: season value so far}}; pace_rest: {team id: {cid: expected amount still to come}}
    (for ratios, the final value); my_rest_var: {cid: variance of each team's remaining amount}.
    Returns {"cats": [...], "points": {team: roto points}, "w": {cid: rank points per unit}}."""
    teams = list(totals)
    out_rows, pts, w = [], {t: 0.0 for t in teams}, {}
    for c in cats:
        cid, rev = c["id"], bool(c.get("rev"))
        fin = {}
        for t in teams:
            if cid in RATIO:
                fin[t] = pace_rest.get(t, {}).get(cid, totals[t].get(cid))
            else:
                fin[t] = float(totals[t].get(cid) or 0) + float(pace_rest.get(t, {}).get(cid) or 0)
        sd = math.sqrt(2 * max(my_rest_var.get(cid, 0.0), 1e-9))
        me = fin.get(my_id)
        exp_pts, dens = {}, 0.0
        for t in teams:
            e = 1.0
            for u in teams:
                if u == t or fin[t] is None or fin[u] is None:
                    continue
                d = (fin[u] - fin[t]) if rev else (fin[t] - fin[u])
                e += Phi(d / sd) if sd > 1e-6 else (1.0 if d > 0 else 0.5 if d == 0 else 0.0)
            exp_pts[t] = e
            pts[t] += e
        if me is not None and sd > 1e-6:
            for u in teams:
                if u != my_id and fin[u] is not None:
                    dens += phi((me - fin[u]) / sd) / sd
        w[cid] = (-dens if rev else dens)
        out_rows.append({"id": cid, "l": label(cid), "n": name(cid), "me": _r(me, cid),
                         "now": _r(totals.get(my_id, {}).get(cid), cid),
                         "pts": round(exp_pts.get(my_id, 0.0), 1), "of": len(teams), "rev": rev})
    rank = sorted(teams, key=lambda t: -pts[t])
    return {"cats": out_rows, "points": {t: round(v, 1) for t, v in pts.items()},
            "rank": rank.index(my_id) + 1 if my_id in rank else None, "w": w}


# ------------------------------------------------------------------ the advice's single number per player
# The advice engine (core, streams, planner, drops, trades) works on one number per player per game. In a categories
# or roto league that number is the player's line valued with category weights, put on the same scale as a points
# league's points so the engine's bars keep their meaning:
#   week value ("cw")   this week's weights: chases the close categories, ignores the decided ones. Drives every
#                       day value this week (streams._with_eff), so moves, streams and lineup calls follow it.
#   neutral value       weights for an even matchup (every category a toss-up). Drives everything that looks past
#                       this week: outlook, season / recent / projected per game, drop protection, long-term cost,
#                       trades. A star stays a star in a week where his categories are already won.
# Scale (STATE["k"]): the best free agents' neutral value per game is set to REF_FA, what a typical free agent
# gives per game in the points model (streams.REPLACEMENT["F"]), so a 1.0 bar means about two-thirds of a
# streamer's game in an even week.
REF_FA, REF_POOL = 1.45, 30
STATE = {"ready": False, "k": 1.0, "w": {}, "w0": {}, "odds": {}, "odds0": {}, "cats": []}


def neutral_odds(odds):
    """The same categories with every one a toss-up (p = 0.5), keeping each one's spread."""
    out = []
    for o in odds:
        q = dict(o)
        q["p"] = 0.5
        out.append(q)
    return out


def line_value(cr, group, w, ob, cats=None):
    return STATE["k"] * value_per_game(cr, group, w, ob, cats or STATE["cats"])


def install(cats, w, odds, w0=None, odds0=None, fas=()):
    """Make these weights the advice's for this build; set the scale from the free agents (raw records with crl)."""
    ob = {o["id"]: o for o in odds}
    ob0 = {o["id"]: o for o in (odds0 if odds0 is not None else odds)}
    STATE.update(cats=list(cats), w=dict(w), w0=dict(w0 if w0 is not None else w), odds=ob, odds0=ob0, k=1.0,
                 ready=True)
    vals = sorted((value_per_game(p.get("cr") or {}, p["group"], STATE["w0"], ob0, cats)
                   for p in fas if p.get("group") in ("F", "D") and p.get("injury") in ("ACTIVE", None)),
                  reverse=True)[:REF_POOL]
    vals = [v for v in vals if v > 0]
    STATE["k"] = REF_FA / (sum(vals) / len(vals)) if vals else 1.0
    return STATE["k"]


def reset():
    STATE.update(ready=False, k=1.0, w={}, w0={}, odds={}, odds0={}, cats=[])


def win_value():
    """This week's value of one goalie win, on the advice's scale (0 when wins aren't a category)."""
    return STATE["k"] * (STATE["w"].get("1") or 0.0) if STATE["ready"] else 0.0


def revalue(p):
    """Turn a raw player record's points fields into category values (see above). No-op until install()."""
    if not STATE["ready"] or "crl" not in p:
        return p
    g, (s, pj, rc, gp, pgp, rgp, prior) = p["group"], p["crl"]
    w0, ob0 = STATE["w0"], STATE["odds0"]
    ppg = line_value(s, g, w0, ob0) if gp else None
    proj = line_value(pj, g, w0, ob0) if pgp else None
    rec = line_value(rc, g, w0, ob0) if rgp else None
    p.update(ppg=ppg, exp_ppg=ppg, proj_ppg=proj, recent_ppg=rec, applied=(ppg or 0.0) * gp)
    if ppg is not None and proj is not None:
        p["outlook"] = (gp * ppg + prior * proj) / (gp + prior)
    else:
        p["outlook"] = ppg if ppg is not None else (proj or 0.0)
    p["cw"] = line_value(p.get("cr") or {}, g, STATE["w"], STATE["odds"])
    return p


def why(add_cr, drop_cr, group_add, group_drop, games_add, games_drop, top=2):
    """The categories a swap helps most this week, by this week's weights: [(label, gain on the advice's scale)]."""
    if not STATE["ready"]:
        return []
    out = []
    for c in STATE["cats"]:
        cid = c["id"]
        wt = STATE["w"].get(cid) or 0.0
        o = STATE["odds"].get(cid) or {}
        ga = value_per_game(add_cr or {}, group_add, {cid: wt}, STATE["odds"], [c]) * games_add
        gd = value_per_game(drop_cr or {}, group_drop, {cid: wt}, STATE["odds"], [c]) * games_drop
        d = STATE["k"] * (ga - gd)
        if d > 0.05:
            out.append((name(cid), round(d, 2), call(o.get("p", 0.5))))
    out.sort(key=lambda x: -x[1])
    return out[:top]


def after_moves(swaps):
    """The week's category odds once the plan's moves are made, by redoing each category with what the moves add
    (not the straight-line sum of the weights, which overstates a week of several moves).
    swaps: [(add cr, add group, add games that count, drop cr, drop group, drop games that count)].
    Returns (expected categories won, chance to win the matchup) or None."""
    if not STATE["ready"] or not STATE["odds"]:
        return None
    ps = []
    for c in STATE["cats"]:
        cid, o = c["id"], STATE["odds"].get(c["id"])
        if not o:
            continue
        if o["sd"] <= 0:
            ps.append(o["p"])
            continue
        me, var = o["me"], o["sd"] ** 2
        if cid in RATIO:
            num, den = (me or 0.0) * (o.get("den_me") or 0.0), o.get("den_me") or 0.0
            for ac, ag, an, dc, dg, dn in swaps:
                a, pa = contrib(ac or {}, cid, ag)
                d, pd = contrib(dc or {}, cid, dg)
                num += a * an - d * dn
                den += (pa or 0) * an - (pd or 0) * dn
            me = num / den if den > 0 else me
        else:
            for ac, ag, an, dc, dg, dn in swaps:
                a, _ = contrib(ac or {}, cid, ag)
                d, _ = contrib(dc or {}, cid, dg)
                me += a * an - d * dn
                var += _disp(cid) * (max(0.0, a) * an - max(0.0, d) * dn) if cid != "15" else PM_VAR * (an - dn)
        if me is None or o["opp"] is None:
            ps.append(o["p"])
            continue
        diff = (o["opp"] - me) if o["rev"] else (me - o["opp"])
        ps.append(Phi(diff / math.sqrt(max(var, 0.25))))
    return round(sum(ps), 1), round(min(0.99, max(0.01, matchup_win(ps))), 3)
