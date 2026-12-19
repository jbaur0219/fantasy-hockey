"""
INJURY WATCH (read-only): notice a new injury on ESPN within a couple of minutes, not at the next scheduled build.

User, 2026-12-15: "Robert Thomas was just listed as out. ESPN shows it but the app still doesn't. I want it listed just
as quick if not earlier with the app suggesting what to do about this situation as well."

The full build reads ESPN about every 20 minutes, so a new OUT could sit unseen for ~20 minutes. The server now asks
ESPN for the league's rosters alone (one small read, every WATCH_S seconds in waking hours) and compares each rostered
player's injury status with the live page. Any difference starts a build right away; that build puts the new status on
every screen, re-plans the week around it and sends the injury push with the plan's answer (build.injury_alerts).

ROSTER WATCH (same read, user 2026-12-19: "my brother activated kaprisov from his IR like 20 mins ago and dropped
barbashev and hes still showing in the ir and barbashev in the lineup. i want all the app always up to date"). Every
team's roster on the live page (adds, drops, IR, bench and lineup spots) is compared with ESPN's on each read too, so
any manager's move in the league reaches every screen within a minute plus one build, not at the next 20-minute one.
"""
import json

WATCH_S = 55                     # seconds between ESPN roster reads (the server loop ticks every minute)
SAME_CHANGE_MIN = 30             # the same difference never starts a second build within this many minutes
QUIET_HOURS = (1, 7)             # Eastern; no reads from 1 AM to 7 AM (keep-fresh sleeps then too)
READ = "https://lm-api-reads.fantasy.espn.com/apis/v3/games/fhl/seasons/{season}/segments/0/leagues/{league}"


def norm(status):
    """ESPN's injuryStatus, with "no status" and ACTIVE (and the rarer NORMAL) as one healthy value."""
    s = str(status or "").upper()
    return "ACTIVE" if s in ("", "ACTIVE", "NORMAL", "NONE") else s


def espn_statuses(js):
    """{team id: {player id: (name, status)}} from a league mRoster read."""
    out = {}
    for t in (js or {}).get("teams") or []:
        ps = {}
        for e in (t.get("roster") or {}).get("entries") or []:
            pl = (e.get("playerPoolEntry") or {}).get("player") or {}
            pid = e.get("playerId") or pl.get("id")
            if pid is None:
                continue
            ps[int(pid)] = (pl.get("fullName") or str(pid), norm(pl.get("injuryStatus") or e.get("injuryStatus")))
        out[t.get("id")] = ps
    return out


def changes(espn_players, live_mine):
    """[(name, status on the page, status on ESPN)] for players on both lists whose injury status differs."""
    page = {}
    for p in live_mine or []:
        try:
            page[int(p["id"])] = norm(p.get("inj"))
        except (KeyError, TypeError, ValueError):
            continue
    out = []
    for pid, (name, st) in sorted((espn_players or {}).items()):
        if pid in page and page[pid] != st:
            out.append((name, page[pid], st))
    return out


def espn_slots(js, slot_name):
    """{team id: {player id: (name, lineup spot)}} from a league mRoster read; slot_name = analyze.slot_name, the same
    names the page's players carry in "slot"."""
    out = {}
    for t in (js or {}).get("teams") or []:
        ps = {}
        for e in (t.get("roster") or {}).get("entries") or []:
            pl = (e.get("playerPoolEntry") or {}).get("player") or {}
            pid = e.get("playerId") or pl.get("id")
            if pid is None:
                continue
            ps[int(pid)] = (pl.get("fullName") or str(pid), slot_name(e.get("lineupSlotId")))
        if t.get("id") is not None:
            out[t["id"]] = ps
    return out


def roster_changes(espn, site_teams):
    """[(team name, player, what)] where a team's roster on the page differs from ESPN's: a player added, dropped, or
    moved between spots (IR, bench, lineup). Teams ESPN didn't answer for are left alone."""
    out = []
    for t in site_teams or []:
        tid = t.get("id")
        if tid not in (espn or {}):
            continue
        now, page = espn[tid], {}
        for p in t.get("players") or []:
            try:
                page[int(p["id"])] = (p.get("n") or str(p["id"]), p.get("slot"))
            except (KeyError, TypeError, ValueError):
                continue
        name = t.get("name") or f"Team {tid}"
        for pid in sorted(set(now) | set(page)):
            if pid not in page:
                out.append((name, now[pid][0], "added"))
            elif pid not in now:
                out.append((name, page[pid][0], "dropped"))
            elif page[pid][1] != now[pid][1]:
                out.append((name, now[pid][0], f"{page[pid][1]} -> {now[pid][1]}"))
    return out


def read_league(cfg, get):
    """Every team's roster in one read (get = analyze.espn_get)."""
    return get(READ.format(**cfg), cfg["cookies"], params=[("view", "mRoster")])


def signature(found):
    """A stable key for a set of differences, so the same one doesn't start build after build."""
    return json.dumps(sorted([list(x) for x in found]))
