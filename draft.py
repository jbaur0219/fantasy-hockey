#!/usr/bin/env python3
"""
DRAFT + HOW HE GOT HERE (READ-ONLY): where every player went in this league's draft, and how his current team got him.
Shown on the player card next to his season fantasy points (user, 2026-12-08: "Showing their total fantasy points for
the season" and "When they were drafted").

  site_data["draft"] = {pid: [overall, round, pick in round, drafting team id, keeper 0/1]}
  site_data["acq"]   = {pid: [how, ms]}   how = "DRAFT" / "ADD" / "TRADE" / ..., ms = when, for rostered players only

Draft picks come from ESPN's `view=mDraftDetail` (draftDetail.picks). A finished draft never changes, so it is kept on
the volume (draft.json) and ESPN is asked again only when there is no saved copy for this season. If it can't be read,
the card falls back to the roster's own record ("Drafted by this team") and says nothing it doesn't know.
"""
import json
import os
from pathlib import Path

import analyze as A


def _path():
    base = Path(os.environ.get("DATA_DIR") or Path(__file__).with_name("data"))
    return base / "draft.json"


def picks_from(league_json):
    """{pid: [overall, round, pick in round, team id, keeper]} from an mDraftDetail answer."""
    dd = (league_json or {}).get("draftDetail") or {}
    out = {}
    for k in dd.get("picks") or []:
        pid = k.get("playerId")
        if not pid or pid < 0:
            continue
        out[str(pid)] = [k.get("overallPickNumber"), k.get("roundId"), k.get("roundPickNumber"),
                         k.get("teamId"), 1 if k.get("keeper") else 0]
    return out


def load(cfg):
    """This season's picks: the saved copy, else ESPN (saved once the draft is done). {} when unreadable."""
    p, season = _path(), str(cfg.get("season"))
    try:
        saved = json.loads(p.read_text(encoding="utf-8"))
        if saved.get("season") == season and saved.get("picks"):
            return saved["picks"]
    except Exception:
        pass
    url = (f"https://lm-api-reads.fantasy.espn.com/apis/v3/games/fhl/seasons/{cfg['season']}"
           f"/segments/0/leagues/{cfg['league']}")
    js = A.espn_get(url, cfg["cookies"], params=[("view", "mDraftDetail")])
    picks = picks_from(js)
    if picks and ((js.get("draftDetail") or {}).get("drafted", True)):
        try:
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(json.dumps({"season": season, "picks": picks}), encoding="utf-8")
        except Exception:
            pass
    return picks


def acquisitions(roster_json):
    """{pid: [acquisitionType, acquisitionDate ms]} for every rostered player, from the mRoster answer."""
    out = {}
    for t in (roster_json or {}).get("teams", []):
        for e in (t.get("roster") or {}).get("entries", []):
            pid = e.get("playerId")
            if pid and e.get("acquisitionType"):
                out[str(pid)] = [e.get("acquisitionType"), e.get("acquisitionDate")]
    return out


def attach(site_data, cfg, roster_json):
    """Put draft picks and acquisitions on the page data. Returns (picks, rostered players with a record)."""
    try:
        site_data["draft"] = load(cfg)
    except (Exception, SystemExit) as e:                 # espn_get exits on a login error: never end the build over an extra
        print(f"  draft picks unreadable ({type(e).__name__}); the card falls back to the roster's record")
        site_data["draft"] = {}
    site_data["acq"] = acquisitions(roster_json)
    return len(site_data["draft"]), len(site_data["acq"])
