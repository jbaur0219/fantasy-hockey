"""
PLAYERS YOU JUST DROPPED: never pitched back to you unless something real changed.

User, 2026-12-18, on Today's brief: "Worth a look: Dmitri Simashev ... ice time up 3.8 minutes" the same night he dropped
Simashev because Ryft's own move told him to, with every move of the week used: "I just dropped [him] based on the move
it told me to make and I've used up all my moves for the week". Ryft contradicted itself.

So every build remembers who left your roster for free agency in the last KEEP_DAYS days (history/drops.json, per
team), from three places, so a drop is caught however it was made:
  - your roster last build vs now (works for every platform),
  - ESPN's executed add/drop transactions (today and the two days before, read by pending.fetch), which also covers
    the first build after this shipped,
  - the game plan's moves (plan_state.json): a drop that was Ryft's own advice is flagged "ryft".

mark(site_data) then tags each such free agent:
  p["drp"] = 1                     nothing has changed: no surface pitches him (streams.add_ok says no, so the game
                                   plan, streams and pickups skip him; the brief, alerts and Ask Ryft skip him too)
  p["drp_why"] = "Up to PP1 ..."   something truly changed since you let him go: he may come back, and every surface
                                   that brings him back says why in a few words
What counts as a real change: a same-position teammate went out after the drop, a better line or power-play spot than
the one he had when you dropped him, or clearly more ice time in his games since (2+ games, +TOI_UP min).
"""
import json

import paths
import roles as R

KEEP_DAYS = 14
TOI_UP = 1.5                 # minutes a night more since the drop, over 2+ games, before we call it a real change
TOI_I = 9                    # ice-time seconds in a skater game-log row (gamelog.py)
DAY_MS = 86400 * 1000
CLAIM_TYPES = {"WAIVER", "FREEAGENT"}
RANK = {"F1": 1, "F2": 2, "F3": 3, "F4": 4, "D1": 1, "D2": 2, "D3": 3}

STATE = {"drops": {}, "logs": {}}


def _file():
    return paths.state("history") / "drops.json"


def _load():
    try:
        return json.loads(_file().read_text(encoding="utf-8"))
    except Exception:
        return {}


def _save(st):
    try:
        import netcache
        if netcache.STATE["mode"] == "replay":           # test replays never write a team's memory
            return
    except Exception:
        pass
    f = _file()
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps(st, indent=1, sort_keys=True), encoding="utf-8")


def _toi(rows):
    t = [r[TOI_I] / 60.0 for r in rows if len(r) > TOI_I and r[TOI_I]]
    return round(sum(t) / len(t), 2) if t else None


def _tx_drops(raw, team_id, now_ms):
    """{player id: when} for your executed add/drop transactions ESPN gave us."""
    out = {}
    for tx in (raw or {}).get("transactions") or []:
        if not isinstance(tx, dict) or tx.get("teamId") != team_id:
            continue
        if str(tx.get("status") or "").upper() != "EXECUTED" or str(tx.get("type") or "").upper() not in CLAIM_TYPES:
            continue
        at = tx.get("processDate") or tx.get("proposedDate") or now_ms
        for it in tx.get("items") or []:
            if isinstance(it, dict) and str(it.get("type") or "").upper() == "DROP" and it.get("playerId") is not None:
                if it.get("fromTeamId") in (None, team_id):
                    out[str(it["playerId"])] = int(at)
    return out


def _ryft_drops():
    """Ids the game plan told you to drop (this matchup's plan, made and still planned)."""
    try:
        st = json.loads(paths.state("plan_state.json").read_text(encoding="utf-8"))
    except Exception:
        return set()
    return {str((m.get("drop") or {}).get("id")) for m in (st.get("done") or []) + (st.get("moves") or [])
            if (m.get("drop") or {}).get("id") is not None}


def update(site_data, raw_tx, team_id, now_ms, logs=None, save=True):
    """Record new drops, forget old ones, and tag the free agents (mark). Returns the drops kept."""
    st = _load()
    drops = {k: v for k, v in (st.get("drops") or {}).items() if now_ms - int(v.get("at") or 0) <= KEEP_DAYS * DAY_MS}
    mine = {str(p["id"]) for p in site_data.get("mine") or []}
    fa = {str(p["id"]): p for p in site_data.get("fas") or []}
    seen = dict(_tx_drops(raw_tx, team_id, now_ms))
    for pid in st.get("roster") or []:                 # left your roster since the last build
        if pid not in mine and pid in fa and pid not in seen:
            seen[pid] = now_ms
    ryft = _ryft_drops()
    logs = logs or {}
    for pid, at in seen.items():
        if pid in mine or now_ms - at > KEEP_DAYS * DAY_MS:
            continue
        old = drops.get(pid)
        if old and abs(int(old["at"]) - at) < DAY_MS:
            if pid in ryft:
                old["ryft"] = 1
            continue
        p = fa.get(pid) or {}
        before = [r for r in logs.get(pid) or [] if r[0] < at][:3]
        drops[pid] = {"at": at, "n": p.get("n"), "ev": p.get("ev"), "pp": int(round(float(p.get("ppu") or 0))),
                      "toi": _toi(before), "ryft": 1 if pid in ryft else 0}
    for pid in list(drops):                            # back on your roster: not a drop anymore
        if pid in mine:
            drops.pop(pid)
    if save and (mine or st):
        _save({"roster": sorted(mine), "drops": drops})
    STATE.update(drops=drops, logs=logs)
    mark(site_data, now_ms)
    return drops


def changed(p, d, now_ms=None):
    """A few words on what truly changed for him since you dropped him, or None."""
    try:
        import dropwhy as DW
        out = DW.went_out(p)
    except Exception:
        out = None
    if out and out[1] > int(d["at"]) and R.is_top(p.get("grp"), p.get("ev"), int(round(float(p.get("ppu") or 0)))):
        return f"Moved up with {str(out[0]).split(' ')[-1]} out."
    pp = int(round(float(p.get("ppu") or 0)))
    if pp == 1 and d.get("pp") != 1:
        return "Up to PP1 since you dropped him."
    ev, was = RANK.get(p.get("ev")), RANK.get(d.get("ev"))
    if ev and was and ev < was and p.get("ev") in R.TIER:
        return f"Up to the {R.TIER[p['ev']]} since your drop."
    since = [r for r in STATE["logs"].get(str(p["id"])) or [] if r[0] > int(d["at"])]
    a = _toi(since) if len(since) >= 2 else None
    if a is not None and d.get("toi") is not None and a - d["toi"] >= TOI_UP:
        return f"Playing {a:.1f} min a night since your drop."
    return None


def mark(site_data, now_ms=None):
    """Tag recently dropped free agents: drp (leave him alone) or drp_why (a real change, say it when he comes back).
    site_data["drops"] lists them for the page: [{id, at, ryft, why}]."""
    rows = []
    for p in site_data.get("fas") or []:
        d = STATE["drops"].get(str(p["id"]))
        p.pop("drp", None)
        p.pop("drp_why", None)
        if not d:
            continue
        why = changed(p, d, now_ms)
        if why:
            p["drp_why"] = why
        else:
            p["drp"] = 1
        rows.append({"id": p["id"], "at": d["at"], "ryft": d.get("ryft", 0), "why": why})
    site_data["drops"] = rows
    return rows
