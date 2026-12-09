#!/usr/bin/env python3
"""Projection check, step 1 (runs in the manual "Projection check" workflow, which has the ESPN cookies): save this
season's per-game fantasy points for the most-owned ~700 players, plus the NHL schedule, to proj_data.json.gz.
Step 2 (tools/proj_check.py) works offline on that file. Read-only: nothing here writes to ESPN."""
import gzip
import json
import sys
from pathlib import Path

import requests

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import analyze as A  # noqa: E402

LIMIT = 700
PERIODS = 90
BATCH = 40


def main(out="proj_data.json.gz"):
    cfg = A.get_config()
    season, league, ck = cfg["season"], cfg["league"], cfg["cookies"]
    base = f"https://lm-api-reads.fantasy.espn.com/apis/v3/games/fhl/seasons/{season}"
    lurl = f"{base}/segments/0/leagues/{league}"
    sched = A.espn_get(base, ck, params=[("view", "proTeamSchedules_wl")])
    flt = {"players": {"filterStatus": {"value": ["FREEAGENT", "WAIVERS", "ONTEAM"]},
                       "filterSlotIds": {"value": list(range(0, 26))}, "limit": LIMIT,
                       "sortPercOwned": {"sortPriority": 1, "sortAsc": False}}}
    lst = A.espn_get(lurl, ck, params=[("view", "kona_player_info")], headers={"x-fantasy-filter": json.dumps(flt)})
    ids = [(it.get("player") or it).get("id") for it in lst.get("players", [])]
    own = {(it.get("player") or it).get("id"): ((it.get("player") or it).get("ownership") or {}).get("percentOwned")
           for it in lst.get("players", [])}
    print(f"players: {len(ids)}")
    players = []
    tries = [(v, per) for per in (PERIODS, 60, 40) for v in ("kona_playercard", "kona_player_info")]
    pick = None
    for k in range(0, len(ids), BATCH):
        part = ids[k:k + BATCH]
        for view, per in ([pick] if pick else tries):
            top = {"value": per, "additionalValue": [f"00{season}", f"10{season}"]}
            f2 = {"players": {"filterIds": {"value": part}, "filterStatsForTopScoringPeriodIds": top}}
            if view == "kona_player_info":
                f2["players"]["limit"] = len(part)
            r = requests.get(lurl, params=[("view", view)], cookies=ck, headers={"x-fantasy-filter": json.dumps(f2)},
                             timeout=60)
            if r.status_code < 400:
                js = r.json()
                got = [(it.get("player") if "player" in it else it) for it in (js.get("players") or [])]
                players += got
                if pick is None:
                    print(f"  works: {view}, {per} days")
                pick = (view, per)
                break
            print(f"  batch {k}: {view} {per} -> HTTP {r.status_code} {r.text[:150]!r}")
    n5 = sum(1 for p in players for s in p.get("stats") or [] if s.get("statSplitTypeId") == 5)
    print(f"fetched {len(players)} players, {n5} per-game entries")
    # NHL standings as they stood each Monday, so the opponent factor can be tested without hindsight
    from datetime import date, timedelta
    standings, d = {}, date(2026, 10, 12)
    while d <= date.today():
        try:
            r = requests.get(f"https://api-web.nhle.com/v1/standings/{d.isoformat()}", timeout=30)
            rows = r.json().get("standings", []) if r.status_code < 400 else []
            standings[d.isoformat()] = {(s.get("teamAbbrev") or {}).get("default"): {
                "pct": s.get("pointPctg"), "gp": s.get("gamesPlayed")} for s in rows}
        except Exception as e:
            print(f"  standings {d}: {e}")
        d += timedelta(days=7)
    print(f"standings: {len(standings)} Mondays")
    with gzip.open(out, "wt") as f:
        json.dump({"season": season, "schedules": sched, "players": players, "own": own, "standings": standings}, f)


if __name__ == "__main__":
    main(*sys.argv[1:])
