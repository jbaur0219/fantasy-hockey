#!/usr/bin/env python3
"""
ESPN READER + PLAYER BASICS (READ-ONLY): reads your ESPN league (rosters, free agents, NHL schedule) with your login
cookies, scores every player in your league's points system, and gives each one an "outlook" (expected points per
game: his luck-adjusted results blended with ESPN's projection). It NEVER adds, drops, trades or changes anything.
"""
import json
import os
import sys
import time
from pathlib import Path

import requests

# ----------------------------------------------------------------------------
# SETTINGS you might want to tweak
# ----------------------------------------------------------------------------
LEAGUE_SHOOTING_PCT = 0.10   # typical NHL shooting percentage
SHOT_PRIOR = 80              # "how many shots before I trust a player's own shooting %"
# Assist luck (backtest 2026-12-11, docs/goalie-b2b-and-assists-2026-12-11.md): assists per 60 minutes are regressed
# toward the league rate for his position, trusting his own rate more as his minutes grow. With no ice time, per game
# instead.
ASSIST_PRIOR_MIN = 400                      # minutes of league-average assists mixed in
LEAGUE_A60 = {"F": 1.28, "D": 0.93}         # assists per 60 minutes, this season's regulars
ASSIST_PRIOR_GP, LEAGUE_APG = 10, {"F": 0.34, "D": 0.31}
S_TOI = 26                                  # season time on ice, seconds (ESPN)
GAMES_PRIOR_SKATER = 15      # how much weight ESPN's projection gets (in games)
GAMES_PRIOR_GOALIE = 8
FREE_AGENT_LIMIT = 300       # how many free agents/waiver players to look at
DAYS_AHEAD = 7               # "games in the next N days"

# ESPN lineup slot numbers (verified against this league)
SLOT_NAMES = {0: "F", 1: "F", 2: "F", 3: "F", 4: "D", 5: "G", 6: "UTIL", 7: "BN"}   # C / LW / RW slots are forward slots
IR_SLOTS = {8, 9, 10}        # injured reserve (anything not in SLOT_NAMES is treated as IR)
# ESPN position ids
POS = {1: "C", 2: "LW", 3: "RW", 4: "D", 5: "G"}
POS_SLOT = {0: "C", 1: "LW", 2: "RW"}   # leagues with separate C / LW / RW spots: which one (the model still counts them as F)
BAD_INJURY = {"OUT", "INJURY_RESERVE", "SUSPENSION"}

# ESPN stat ids (verified against real data)
S_G, S_A, S_PPP, S_GWG, S_SOG, S_HIT, S_BLK, S_GP = 13, 14, 37, 22, 29, 31, 32, 30
S_GW, S_GA, S_SA, S_SV, S_GAA = 1, 4, 3, 6, 10


# ----------------------------------------------------------------------------
# Setup helpers
# ----------------------------------------------------------------------------
def load_env(path=".env"):
    p = Path(path)
    if not p.exists():
        return
    for line in p.read_text().splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


def get_config():
    load_env()
    s2, swid = os.environ.get("ESPN_S2", ""), os.environ.get("SWID", "")
    if (os.environ.get("PLATFORM") or "espn").lower() == "yahoo":
        return yahoo_config(s2, swid)
    public = os.environ.get("ESPN_PUBLIC") == "1" and not (s2 or swid)    # a public league: no login needed to read it
    if not public and (not s2 or not swid or "paste" in s2.lower() or "paste" in swid.lower()):
        sys.exit(
            "Missing login cookies.\n"
            "Open the .env file in this folder and fill in ESPN_S2 and SWID.\n"
            "See README.md, step 3."
        )
    return {
        "league": os.environ.get("LEAGUE_ID", "557638258"),
        "team": int(os.environ.get("TEAM_ID", "1")),
        "season": int(os.environ.get("SEASON", "2027")),
        "platform": os.environ.get("PLATFORM", "espn"),
        "cookies": {} if public else {"espn_s2": s2, "SWID": swid},
    }


def yahoo_config(s2, swid):
    """A Yahoo team's build (platforms/yahoo.py). Yahoo numbers its seasons by the year they start (2026 = 2026-27);
    ESPN, whose player stats and NHL schedule the model reads, by the year they end, so the ESPN season is one more.
    ESPN is read only for player stats, through the operator's league (ESPN_POOL_LEAGUE); nothing league-specific."""
    ys = int(os.environ.get("SEASON") or "2026")
    ESPN_GUARD["pool"] = os.environ.get("ESPN_POOL_LEAGUE") or ""
    ESPN_GUARD["on"] = True
    return {"platform": "yahoo", "league": os.environ.get("LEAGUE_ID", ""), "team": int(os.environ.get("TEAM_ID", "1")),
            "season": ys + 1, "yahoo_season": ys, "yahoo_token": os.environ.get("YAHOO_TOKEN", ""),
            "pool_league": ESPN_GUARD["pool"], "cookies": {"espn_s2": s2, "SWID": swid} if s2 and swid else {}}


# A team on another platform has no ESPN league: every ESPN request about one (lineups by day, claims, game logs...)
# is refused here, so each of those extras skips itself, except the player-stats read through ESPN_POOL_LEAGUE.
ESPN_GUARD = {"on": False, "pool": ""}


# ESPN's read server has brief hiccups (a 502/503, a dropped connection, a half-sent answer). One of those used to
# fail the whole build, so the app kept old data and three in a row sent "updates are failing". Each read is tried
# again after these waits (seconds); a refusal (401/403/404...) is never retried.
RETRY_WAITS = (3, 10)
RETRY_CODES = {429, 500, 502, 503, 504}


def espn_get(url, cookies, params=None, headers=None, tries=None):
    if ESPN_GUARD["on"] and "/leagues/" in url and not (ESPN_GUARD["pool"] and url.rstrip("/").endswith(
            f"/leagues/{ESPN_GUARD['pool']}")):
        raise ValueError("this team isn't in an ESPN league")
    tries = len(RETRY_WAITS) + 1 if tries is None else max(1, tries)
    for n in range(tries):
        last = n == tries - 1
        try:
            r = requests.get(url, cookies=cookies, params=params, headers=headers, timeout=30)
        except (requests.ConnectionError, requests.Timeout) as e:
            if last:
                raise
            _espn_wait(n, f"{type(e).__name__}")
            continue
        if r.status_code in (401, 403):
            sys.exit(
                "ESPN rejected your login cookies (they probably expired).\n"
                "Copy fresh ESPN_S2 and SWID values into .env (README step 3) and run again."
            )
        if r.status_code in RETRY_CODES and not last:
            _espn_wait(n, f"HTTP {r.status_code}")
            continue
        r.raise_for_status()
        try:
            return r.json()
        except ValueError:                            # a cut-off or HTML answer with a 200
            if last:
                raise
            _espn_wait(n, "an unreadable answer")


def _espn_wait(n, why):
    w = RETRY_WAITS[min(n, len(RETRY_WAITS) - 1)] if RETRY_WAITS else 0
    print(f"  (ESPN hiccup: {why}; trying again in {w}s)", flush=True)
    time.sleep(w)


# ----------------------------------------------------------------------------
# Fetch from ESPN
# ----------------------------------------------------------------------------
def fetch_all(cfg):
    season, league, cookies = cfg["season"], cfg["league"], cfg["cookies"]
    base = f"https://lm-api-reads.fantasy.espn.com/apis/v3/games/fhl/seasons/{season}"
    league_url = f"{base}/segments/0/leagues/{league}"

    roster = espn_get(league_url, cookies, params=[("view", "mRoster"), ("view", "mTeam")])
    schedules = espn_get(base, cookies, params=[("view", "proTeamSchedules_wl")])

    ffilter = {
        "players": {
            "filterStatus": {"value": ["FREEAGENT", "WAIVERS"]},
            "filterSlotIds": {"value": list(range(0, 26))},
            "limit": FREE_AGENT_LIMIT,
            "sortPercOwned": {"sortPriority": 1, "sortAsc": False},
            "sortDraftRanks": {"sortPriority": 100, "sortAsc": True, "value": "STANDARD"},
        }
    }
    fa = espn_get(
        league_url, cookies,
        params=[("view", "kona_player_info")],
        headers={"x-fantasy-filter": json.dumps(ffilter)},
    )
    return {"roster": roster, "schedules": schedules, "free_agents": fa}


# ----------------------------------------------------------------------------
# Turn raw ESPN data into simple player records
# ----------------------------------------------------------------------------
def num(d, key):
    try:
        return float(d.get(str(key), 0) or 0)
    except (TypeError, ValueError):
        return 0.0


def injury_return(pl):
    """ESPN's estimate for an injured player: "YYYY-MM-DD", "season" (out for the season) or None. Lives in
    injuryDetails ({"expectedReturnDate": [2026, 12, 12], "outForSeason": false, "type": "Lower Body"}); checked on the
    Nov 20 snapshot, where every DTD / OUT / IR player had one. Healthy players get None even if a stale date is left."""
    if pl.get("injuryStatus") in (None, "ACTIVE"):
        return None
    det = pl.get("injuryDetails") or {}
    if det.get("outForSeason"):
        return "season"
    d = det.get("expectedReturnDate")
    try:
        y, m, dd = (int(x) for x in d)
        return f"{y:04d}-{m:02d}-{dd:02d}"
    except (TypeError, ValueError):
        return None


def attach_returns(site_data, raw_players):
    """Add ESPN's expected return ("ret") and injury type ("ity") to every injured player in the page data. The roster
    and free-agent views ESPN gives us leave injuryDetails out; the kona_playercard view the game log already downloads
    has it (checked on the Nov 20 snapshot: mRoster 0 of 65 injured players, kona_playercard all of them). Returns how
    many players got a date."""
    det = {}
    for pl in raw_players or []:
        if pl.get("id") is not None and pl.get("injuryStatus") not in (None, "ACTIVE"):
            det[pl["id"]] = (injury_return(pl), (pl.get("injuryDetails") or {}).get("type"))
    seen, n = set(), 0
    groups = [site_data.get("mine") or [], site_data.get("fas") or []]
    groups += [t.get("players") or [] for t in site_data.get("teams") or []]
    for ps in groups:
        for p in ps:
            if id(p) in seen or p.get("inj") in (None, "ACTIVE") or p.get("id") not in det:
                continue
            seen.add(id(p))
            ret, ty = det[p["id"]]
            if ret:
                p["ret"] = ret
                n += 1
            if ty:
                p["ity"] = ty
    return n


def assist_luck(a, toi_sec, gp, group):
    """Assists above (+) or below (-) what we'd expect: his assists per 60 minutes pulled toward the league rate for
    his position by ASSIST_PRIOR_MIN minutes. Without ice time, his assists per game pulled toward the league's."""
    g = "D" if group == "D" else "F"
    if not gp:
        return 0.0
    if toi_sec and toi_sec > 0:
        mins = toi_sec / 60.0
        exp_a = (a + ASSIST_PRIOR_MIN * LEAGUE_A60[g] / 60.0) / (mins + ASSIST_PRIOR_MIN) * mins
    else:
        exp_a = (a + ASSIST_PRIOR_GP * LEAGUE_APG[g]) / (gp + ASSIST_PRIOR_GP) * gp
    return a - exp_a


def parse_player(pl, season, slot=None, status=None):
    pos = POS.get(pl.get("defaultPositionId"), "?")
    group = "G" if pos == "G" else ("D" if pos == "D" else "F")
    by_id = {s.get("id"): s for s in pl.get("stats", [])}
    cur = by_id.get(f"00{season}", {})
    proj = by_id.get(f"10{season}", {})
    l15 = by_id.get(f"02{season}", {})
    cs, ps, rs = cur.get("stats", {}), proj.get("stats", {}), l15.get("stats", {})

    gp = num(cs, S_GP)
    applied = float(cur.get("appliedTotal", 0) or 0)
    ppg = applied / gp if gp else None
    proj_gp = num(ps, S_GP)
    proj_ppg = float(proj.get("appliedTotal", 0) or 0) / proj_gp if proj_gp else None
    r_gp = num(rs, S_GP)
    recent_ppg = float(l15.get("appliedTotal", 0) or 0) / r_gp if r_gp else None

    p = {
        "id": pl.get("id"), "name": pl.get("fullName", "?"), "pos": pos, "group": group,
        "team_id": pl.get("proTeamId"), "slot": slot, "status": status,
        "own": (pl.get("ownership") or {}).get("percentOwned"),
        "own_chg": (pl.get("ownership") or {}).get("percentChange"),
        "start": (pl.get("ownership") or {}).get("percentStarted"),
        "injury": pl.get("injuryStatus", "ACTIVE"), "ret": injury_return(pl),
        "inj_type": (pl.get("injuryDetails") or {}).get("type") if pl.get("injuryStatus") not in (None, "ACTIVE") else None,
        "gp": gp, "applied": applied, "ppg": ppg, "proj_ppg": proj_ppg,
        "recent_ppg": recent_ppg, "recent_gp": r_gp, "flags": [],
        # forward positions he can fill (C / LW / RW) and the one he is in today, for lineup tips in leagues that
        # have separate C / LW / RW spots (2026-12-11)
        "el": [POS_SLOT[s] for s in (pl.get("eligibleSlots") or []) if s in POS_SLOT],
        "ps": POS_SLOT.get(slot) if isinstance(slot, int) else None,
    }

    if group == "G":
        sa, sv = num(cs, S_SA), num(cs, S_SV)
        p.update({"wins": num(cs, S_GW), "ga": num(cs, S_GA),
                  "svp": (sv / sa) if sa else None, "exp_ppg": ppg})
        gaa = num(cs, S_GAA)                     # ESPN GAA; NHL.com's value replaces it in enrich when available
        if p["gp"] and 0 < gaa < 15:
            p["gaa"] = gaa
        prior = GAMES_PRIOR_GOALIE
    else:
        g, sog = num(cs, S_G), num(cs, S_SOG)
        # Regress shooting % toward the league average: few shots -> trust the average more.
        exp_g = (g + SHOT_PRIOR * LEAGUE_SHOOTING_PCT) / (sog + SHOT_PRIOR) * sog if sog or g else 0
        import league as L
        exp_pts = applied - L.settings().goal_points(group) * (g - exp_g)   # swap real goals for "expected" goals
        p.update({"g": g, "a": num(cs, S_A), "sog": sog, "hit": num(cs, S_HIT),
                  "blk": num(cs, S_BLK), "ppp": num(cs, S_PPP),
                  "sh_pct": (g / sog) if sog else None,
                  "exp_ppg": (exp_pts / gp) if gp else None})
        prior = GAMES_PRIOR_SKATER

    if group != "G" and gp:
        import league as L
        p["ax"] = assist_luck(p["a"], num(cs, S_TOI), gp, group)        # assists above what his minutes usually give
        p["exp_ppg"] -= L.settings().assist_points(group) * p["ax"] / gp

    # OUTLOOK = what we expect going forward, per game.
    # Start from ESPN's projection, then move toward the player's "luck-adjusted" results
    # as he plays more games.
    base_ppg = p["exp_ppg"]
    if base_ppg is not None and proj_ppg is not None:
        p["outlook"] = (gp * base_ppg + prior * proj_ppg) / (gp + prior)
    elif proj_ppg is not None:
        p["outlook"] = proj_ppg
    elif base_ppg is not None:
        p["outlook"] = base_ppg
    else:
        p["outlook"] = 0.0

    p["flags"] = make_flags(p)
    import league as L
    if L.cats():                          # categories / roto league: each category per game (cats.py)
        import cats as CT
        p["cr"] = CT.rates(pl, season, group, L.cats())
        p["crl"] = CT.lines(pl, season, group, L.cats())
        if CT.STATE["ready"]:                 # the week's weights are known: value him in categories
            CT.revalue(p)
            p["flags"] = make_flags(p)
    return p


def make_flags(p):
    out = []
    gp, ppg, proj = p["gp"], p["ppg"], p["proj_ppg"]
    if p["group"] == "G":
        if gp >= 5 and p["svp"] is not None:
            if p["svp"] < 0.890:
                out.append(f"Poor save % ({p['svp']:.3f}) - likely to bounce back, but risky")
            elif p["svp"] > 0.925:
                out.append(f"Hot save % ({p['svp']:.3f}) - may cool off")
    else:
        if gp >= 8 and p.get("sog", 0) >= 25 and p.get("sh_pct") is not None:
            if p["sh_pct"] >= 0.16:
                out.append(f"Shooting hot ({p['sh_pct']:.0%}) - goals likely to cool")
            elif p["sh_pct"] <= 0.05:
                out.append(f"Shooting cold ({p['sh_pct']:.0%}) - goals due to rise")
    if gp >= 8 and ppg is not None and proj is not None:
        if ppg - proj <= -0.5:
            out.append("Well below ESPN projection")
        elif ppg - proj >= 0.5:
            out.append("Well above ESPN projection")
    if p["recent_gp"] >= 4 and p["recent_ppg"] is not None and ppg is not None:
        if p["recent_ppg"] - ppg >= 0.6:
            out.append("Hot last 15 days")
        elif p["recent_ppg"] - ppg <= -0.6:
            out.append("Cold last 15 days")
    if p["injury"] not in ("ACTIVE", None):
        out.append(f"Injury: {p['injury']}")
    return out


def team_info(schedules, sp, days):
    """Returns ({team_id: abbrev}, {team_id: games in next `days` days})."""
    abbr, games = {}, {}
    for t in schedules.get("settings", {}).get("proTeams", []):
        tid = t.get("id")
        abbr[tid] = t.get("abbrev", "?")
        gbp = t.get("proGamesByScoringPeriod") or {}
        games[tid] = sum(len(gbp.get(str(sp + i), [])) for i in range(days))
    return abbr, games


def build_players(data, cfg):
    season = cfg["season"]
    sp = data["roster"].get("scoringPeriodId", 1)
    abbr, games = team_info(data["schedules"], sp, DAYS_AHEAD)

    mine = []
    for t in data["roster"].get("teams", []):
        if t.get("id") == cfg["team"]:
            for e in t.get("roster", {}).get("entries", []):
                mine.append(parse_player(e["playerPoolEntry"]["player"], season,
                                         slot=e.get("lineupSlotId")))
    fas = []
    for e in data["free_agents"].get("players", []):
        fas.append(parse_player(e["player"], season, status=e.get("status")))

    for p in mine + fas:
        p["team"] = abbr.get(p["team_id"], "?")
        p["g7"] = games.get(p["team_id"], 0)
        p["week_pts"] = p["outlook"] * p["g7"]
    return mine, fas


def slot_name(s):
    return SLOT_NAMES.get(s, "IR")
