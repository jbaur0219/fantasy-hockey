#!/usr/bin/env python3
"""
Deeper stats for the fantasy tool (READ-ONLY, public data only).

Sources
  - NHL.com official stats API: ice time, power-play time, hits/blocks per 60, goalie starts, quality starts
  - MoneyPuck.com (free, credit required): expected goals for skaters, expected goals against for goalies

What it changes
  - Skaters: "expected" points now use expected goals (xG) instead of just regressing shooting %.
  - Goalies: save % is regressed toward the league average (small samples fool everyone).
  - Players with no ESPN projection are pulled toward a replacement-level prior, so a 4-game hot streak
    no longer looks like a star.
  - Goalie start chance uses real games started.
  - Extra stats and flags are attached to each player for the website.

It plugs into analyze.py / dashboard.py by wrapping a few of their functions, so nothing else has to change.
If any data source fails, the tool carries on with what it has.
"""
import csv
import io
import json
import os
import time
from pathlib import Path
import re
import unicodedata

import requests

import analyze as A
import dashboard as D

UA = {"User-Agent": "Mozilla/5.0 (personal fantasy hockey tool)"}
XG_WEIGHT = 0.6            # how much of a skater's expected goals comes from xG (rest from his shrunk real goals)
SV_PRIOR_SHOTS = 600       # shots of "average goalie" mixed in when judging a goalie's save %
LEAGUE_SV = 0.903
PRIORS = {"F": 1.45, "D": 1.5, "G": 1.0}        # replacement-level points per game (per start for goalies)
PRIOR_GAMES = {"F": 12, "D": 12, "G": 6}        # how strongly that prior counts when there is no ESPN projection
SUFFIXES = {"jr", "sr", "ii", "iii", "iv"}

STATE = {"idx": {"sk": {}, "gk": {}}, "abbr": {}, "matched": 0, "missed": [], "errors": 0, "mp": {}}
_orig_parse = A.parse_player
_orig_start_prob = D.start_prob


# ---------------------------------------------------------------------------
# Loading data
# ---------------------------------------------------------------------------
def norm(name):
    s = unicodedata.normalize("NFKD", name or "").encode("ascii", "ignore").decode().lower()
    s = re.sub(r"[^a-z\s]", " ", s)
    return " ".join(w for w in s.split() if w not in SUFFIXES)


def fnum(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def _get(url, params=None):
    try:
        r = requests.get(url, params=params, headers=UA, timeout=40)
        r.raise_for_status()
        return r
    except Exception as e:
        print(f"  (could not load {url.split('//')[1][:55]}: {e})")
        return None


NHL_PAGE = 100              # NHL.com now returns at most 100 rows per request (limit=-1 is ignored), so page through


def nhl_params(season_id, start):
    """The query in the exact shape NHL.com's own stats pages send. Since 2026-12-17 the API answers anything else with
    400 "Unsupported request" (SEASON for "seasonId=X", CANONICAL_ORDER when gameTypeId isn't first): keep the
    isAggregate/isGame flags, this key order, and gameTypeId before the seasonId range."""
    return {"isAggregate": "false", "isGame": "false", "sort": '[{"property":"playerId","direction":"ASC"}]',
            "start": start, "limit": NHL_PAGE,
            "cayenneExp": f"gameTypeId=2 and seasonId<={season_id} and seasonId>={season_id}"}


def nhl_report(report, season_id):
    """Every row of an NHL.com stats report, a page at a time (sorted by player id so pages never overlap)."""
    rows, start = [], 0
    while True:
        r = _get(f"https://api.nhle.com/stats/rest/en/{report}", nhl_params(season_id, start))
        if not r:
            break
        body = r.json()
        page = body.get("data", [])
        rows += page
        total = body.get("total") or 0
        start += len(page)
        if not page or start >= total or start >= 5000:
            break
    if rows:
        print(f"  NHL.com {report}: {len(rows)} rows")
    return rows


MP_KEEP = ("playerId", "situation", "I_F_xGoals", "onIce_xGoalsPercentage", "xGoals", "goals",
           "I_F_goals", "OnIce_F_goals", "OnIce_F_xGoals")   # on-ice: teammates' finishing luck (Trade finder tags)
MP_STALE_H = 72             # a saved MoneyPuck copy older than this is flagged in the data check


def _mp_path(kind, year):
    base = Path(os.environ.get("DATA_DIR") or Path(__file__).with_name("data"))
    return base / f"moneypuck_{kind}_{year}.json"


def moneypuck(kind, year):
    """MoneyPuck's season xG rows. A failed download (2026-12-09: one build couldn't reach it and Today showed "Check
    the data") tries once more, then uses the last good copy saved on the volume. Season xG moves slowly, so a copy
    from the last few days is as good as live; only a missing or old copy is reported (STATE["mp"])."""
    url = f"https://moneypuck.com/moneypuck/playerData/seasonSummary/{year}/regular/{kind}.csv"
    r = _get(url) or _get(url)
    path = _mp_path(kind, year)
    if r:
        rows = [{k: row.get(k) for k in MP_KEEP} for row in csv.DictReader(io.StringIO(r.text))
                if row.get("situation") == "all"]
        if rows:
            STATE["mp"][kind] = 0.0
            try:
                import netcache
                if netcache.STATE["mode"] != "replay":
                    path.parent.mkdir(parents=True, exist_ok=True)
                    path.write_text(json.dumps({"t": time.time(), "rows": rows}))
            except Exception as e:
                print(f"  (could not save MoneyPuck copy: {e})")
            return rows
    try:
        saved = json.loads(path.read_text())
        age = (time.time() - saved["t"]) / 3600
        STATE["mp"][kind] = age
        print(f"  MoneyPuck {kind}: using the copy saved {age:.0f} h ago")
        return saved["rows"]
    except Exception:
        STATE["mp"][kind] = None
        return []


def _merge(store, rows, name_key, fields):
    for row in rows:
        pid = row.get("playerId")
        if pid is None:
            continue
        d = store.setdefault(int(pid), {"name": row.get(name_key), "teams": row.get("teamAbbrevs") or ""})
        for src, dst in fields.items():
            if row.get(src) is not None:
                d[dst] = row[src]


def load(season):
    """Returns {'sk': {...}, 'gk': {...}} keyed by NHL player id."""
    sid = f"{season - 1}{season}"
    sk, gk = {}, {}
    _merge(sk, nhl_report("skater/summary", sid), "skaterFullName", {"gamesPlayed": "gp", "timeOnIcePerGame": "toi",
                                                                     "positionCode": "pos"})
    _merge(sk, nhl_report("skater/timeonice", sid), "skaterFullName", {"ppTimeOnIcePerGame": "pp"})
    _pp_share(sk)
    _merge(sk, nhl_report("skater/realtime", sid), "skaterFullName", {"hitsPer60": "h60", "blockedShotsPer60": "b60"})
    _merge(gk, nhl_report("goalie/summary", sid), "goalieFullName", {"gamesStarted": "gs", "gamesPlayed": "gp",
                                                                     "goalsAgainstAverage": "gaa"})
    _merge(gk, nhl_report("goalie/advanced", sid), "goalieFullName", {"qualityStartsPct": "qs"})
    # age and draft pick, for keeper and dynasty leagues (dynasty.py); harmless anywhere else
    _merge(sk, nhl_report("skater/bios", sid), "skaterFullName", {"birthDate": "bd", "draftOverall": "dpk"})
    _merge(gk, nhl_report("goalie/bios", sid), "goalieFullName", {"birthDate": "bd", "draftOverall": "dpk"})
    for row in moneypuck("skaters", season - 1):
        d = sk.get(int(float(row["playerId"])))
        if d is not None:
            d["ixg"] = fnum(row.get("I_F_xGoals"))
            d["xgf"] = fnum(row.get("onIce_xGoalsPercentage"))
            og, oxg, ig, ixg = (fnum(row.get(k)) for k in ("OnIce_F_goals", "OnIce_F_xGoals", "I_F_goals", "I_F_xGoals"))
            if None not in (og, oxg, ig, ixg):
                d["ogx"] = (og - ig) - (oxg - ixg)   # teammates' goals vs expected with him on the ice (assist luck)
    for row in moneypuck("goalies", season - 1):
        d = gk.get(int(float(row["playerId"])))
        xg, g = fnum(row.get("xGoals")), fnum(row.get("goals"))
        if d is not None and xg is not None and g is not None:
            d["gsax"] = xg - g                       # goals saved above expected
    print(f"  NHL/MoneyPuck data: {len(sk)} skaters ({sum(1 for d in sk.values() if 'ixg' in d)} with xG), "
          f"{len(gk)} goalies ({sum(1 for d in gk.values() if 'gsax' in d)} with xG)")
    return {"sk": sk, "gk": gk}


def _pp_share(sk):
    """pps = his share of his team's power-play time a game (Deep stats tab). Each team's PP time is the sum of its
    skaters' PP seconds over 5 (five skaters on the ice), per team game; a traded player counts for his current team."""
    tot, tgp = {}, {}
    for d in sk.values():
        tm = (d.get("teams") or "").replace(" ", "").split(",")[-1]
        pp, gp = fnum(d.get("pp")), d.get("gp") or 0
        if not tm or pp is None or not gp:
            continue
        d["_tm"] = tm
        tot[tm] = tot.get(tm, 0.0) + pp * gp / 5.0
        tgp[tm] = max(tgp.get(tm, 0), gp)
    for d in sk.values():
        tm = d.pop("_tm", None)
        pp = fnum(d.get("pp"))
        if tm and pp is not None and tot.get(tm) and tgp.get(tm):
            d["pps"] = min(1.0, pp / (tot[tm] / tgp[tm]))


def _index(store):
    idx = {}
    for d in store.values():
        idx.setdefault(norm(d.get("name")), []).append(d)
    return idx


def _find(group, name, team_id):
    idx = STATE["idx"]["gk" if group == "G" else "sk"]
    cands = idx.get(norm(name), [])
    if not cands:                                        # "Elias N. Pettersson" on ESPN is "Elias Pettersson" on NHL.com
        short = " ".join(w for w in norm(name).split() if len(w) > 1)
        cands = idx.get(short, [])
    if group in ("F", "D") and len(cands) > 1:           # two players with one name: match forward/defense too
        same_pos = [c for c in cands if (c.get("pos") == "D") == (group == "D")]
        cands = same_pos or cands
    if len(cands) <= 1:
        return cands[0] if cands else None
    espn = STATE["abbr"].get(team_id)
    nhl = D.NHL_ABBR.get(espn, espn)
    same = [c for c in cands if nhl and nhl in (c.get("teams") or "").split(",")]
    pool = same or cands
    return max(cands, key=lambda c: c.get("gp") or 0)


# ---------------------------------------------------------------------------
# The upgraded model
# ---------------------------------------------------------------------------
def _enrich_skater(p, c):
    toi, pp = fnum(c.get("toi")), fnum(c.get("pp"))
    p["toi"] = toi / 60.0 if toi else None
    p["pp"] = pp / 60.0 if pp is not None else None
    p["h60"], p["b60"] = fnum(c.get("h60")), fnum(c.get("b60"))
    p["pps"] = c.get("pps")
    p["xgf"] = c.get("xgf")
    ixg = c.get("ixg")
    gp, g, sog = p["gp"], p.get("g", 0), p.get("sog", 0)
    if ixg is not None and gp > 0:
        shrunk = (g + A.SHOT_PRIOR * A.LEAGUE_SHOOTING_PCT) / (sog + A.SHOT_PRIOR) * sog if (sog or g) else 0
        exp_g = XG_WEIGHT * ixg + (1 - XG_WEIGHT) * shrunk
        import league as L
        p["exp_ppg"] = (p["applied"] - L.settings().goal_points(p.get("group", "F")) * (g - exp_g)
                        - L.settings().assist_points(p.get("group", "F")) * (p.get("ax") or 0.0)) / gp
        p["ixg"] = ixg
        p["gx"] = g - ixg
        if c.get("ogx") is not None:
            p["ogx"] = c["ogx"]


def _enrich_goalie(p, c, pl, season):
    stats = {s.get("id"): s for s in pl.get("stats", [])}.get(f"00{season}", {}).get("stats", {})
    sa, sv = A.num(stats, A.S_SA), A.num(stats, A.S_SV)
    p["gs"] = fnum(c.get("gs"))
    qs = fnum(c.get("qs"))
    p["qs"] = qs
    p["gsax"] = c.get("gsax")
    gaa = fnum(c.get("gaa"))
    if gaa is not None and 0 <= gaa < 15:
        p["gaa"] = gaa                                           # NHL.com goals-against average (per 60 min)
    if sa > 0 and p["gp"] > 0 and p["ppg"] is not None:
        sv_reg = (sv + SV_PRIOR_SHOTS * LEAGUE_SV) / (sa + SV_PRIOR_SHOTS)
        extra_saves = (sv_reg - sv / sa) * (sa / p["gp"])        # per start
        p["exp_ppg"] = p["ppg"] + 2.2 * extra_saves              # each extra save = +0.2 and one fewer goal against (+2)


def _finish(p):
    """Recompute outlook (with the replacement-level prior when ESPN has no projection) and flags."""
    g, gp, base, proj = p["group"], p["gp"], p["exp_ppg"], p["proj_ppg"]
    if proj is not None:
        w = A.GAMES_PRIOR_GOALIE if g == "G" else A.GAMES_PRIOR_SKATER
        p["outlook"] = (gp * base + w * proj) / (gp + w) if base is not None else proj
    else:
        w = PRIOR_GAMES[g]
        p["outlook"] = (gp * base + w * PRIORS[g]) / (gp + w) if base is not None else PRIORS[g]
    flags = A.make_flags(p)
    if g == "G":
        gsax = p.get("gsax")
        if gsax is not None and p["gp"] >= 5 and abs(gsax) >= 3:
            flags.append(f"Saving {gsax:+.1f} goals vs expected")
    else:
        if p.get("pp") is not None and p["pp"] >= 2.5:
            flags.append(f"Top power-play role ({p['pp']:.1f} PP min/game)")
        gx = p.get("gx")
        if gx is not None and gp >= 8:
            if gx >= 2.5:
                flags.append(f"Scoring {gx:+.1f} goals above expected - likely to cool")
            elif gx <= -2.5:
                flags.append(f"Scoring {gx:+.1f} goals below expected - due to rise")
    p["flags"] = flags


def age_from(bd, today=None):
    """Age in years (one decimal) from an NHL.com birth date 'YYYY-MM-DD', or None."""
    import datetime as dt
    try:
        b = dt.date.fromisoformat(str(bd)[:10])
    except (TypeError, ValueError):
        return None
    t = today or dt.date.today()
    return round((t - b).days / 365.25, 1)


def _bio(p, c):
    age = age_from(c.get("bd"))
    if age is not None and 16 <= age <= 50:
        p["age"] = age
    pk = c.get("dpk")
    if isinstance(pk, (int, float)) and pk > 0:
        p["dpk"] = int(pk)


def _wrapped_parse(pl, season, slot=None, status=None):
    p = _orig_parse(pl, season, slot=slot, status=status)
    try:
        c = _find(p["group"], pl.get("fullName"), pl.get("proTeamId"))
        if c is not None:
            STATE["matched"] += 1
            _bio(p, c)
            if p["group"] == "G":
                _enrich_goalie(p, c, pl, season)
            else:
                _enrich_skater(p, c)
        else:
            STATE["missed"].append(pl.get("fullName"))
        _finish(p)
        if p.get("cw") is not None:         # categories / roto: the values are category values (cats.py), not points
            import cats as CT
            CT.revalue(p)
            p["flags"] = A.make_flags(p)
    except Exception:                       # never let a data hiccup break the site
        STATE["errors"] += 1
    return p


def _start_prob(p, standings):
    gs = p.get("gs")
    if gs is not None:
        return D.clamp(gs / D.team_games_played(p["team"], standings), 0.15, 0.9)
    return _orig_start_prob(p, standings)


def install(nhl, abbr):
    """Turn the upgraded model on. abbr = {ESPN pro team id: abbreviation}."""
    STATE["idx"] = {"sk": _index(nhl["sk"]), "gk": _index(nhl["gk"])}
    STATE["abbr"] = abbr
    A.parse_player = _wrapped_parse
    D.start_prob = _start_prob


def summary():
    miss = sorted(set(m for m in STATE["missed"] if m))
    return (f"enrichment: {STATE['matched']} players matched, {len(miss)} not matched, "
            f"{STATE['errors']} errors" + (f" (e.g. {', '.join(miss[:8])})" if miss else ""))
