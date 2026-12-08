"""
PLAYER RANKS (READ-ONLY): one clear rank for every NHL player, shown on the player card and in Compare.

Why our own: ESPN's rank mixes its own projections, default scoring and a position split the user's league doesn't
use, and never says what it measures. Ours says exactly one thing:

  rank = where he stands among every NHL player in his lineup group (forwards / defense / goalies; the league's
         lineup uses F, D and G spots), by projected fantasy points a game in THIS league's scoring
         (the same "Projected" number the card leads with and every suggestion uses).
  Goalies: projected points a start x his share of his team's starts, so a backup doesn't outrank a starter.

Plus his rank at his own position (C / LW / RW / D / G), his rank in total points so far this season, and a tier
in plain English based on how many players at his group start in a league this size.

  p["rk"] = {"g": group rank, "gn": players ranked in the group, "p": position rank, "pn": players at the position,
             "s": season-points rank in the group, "t": tier 0-4, goalies also "sh": share of team starts}
Tiers: 0 Elite (top one-per-team), 1 Strong starter (top half of the league's starters), 2 Starter (inside the
league's starters), 3 Streamer (just outside: worth a spot on the right week), 4 Replaceable (a free agent
could give about the same).
"""

GROUPS = ("F", "D", "G")


def _lists(site_data, pool=None):
    out = [site_data.get("mine", []), site_data.get("fas", [])]
    out += [t.get("players", []) for t in site_data.get("teams", [])]
    if pool:
        out.append(pool.get("p", []))
    return out


def _gshare(players):
    """Each goalie's share of his NHL team's starts so far, pulled toward 60% (a starter's usual share) by 10 games,
    so a starter who missed a few weeks isn't ranked like a backup."""
    tot = {}
    for p in players:
        tot[p.get("tm")] = tot.get(p.get("tm"), 0) + (p.get("gp") or 0)
    return {p["id"]: ((p.get("gp") or 0) + 6.0) / (tot.get(p.get("tm"), 0) + 10.0) for p in players}


def value(p, share=None):
    """The number a player is ranked by (projected points a game; goalies per team game)."""
    v = p.get("out") or 0.0
    if p.get("grp") == "G":
        v *= share if share is not None else 0.5
    return v


def tier(rank, n_teams, starters):
    if rank <= n_teams:
        return 0
    if rank <= starters / 2:
        return 1
    if rank <= starters:
        return 2
    if rank <= starters * 1.35:
        return 3
    return 4


def attach(site_data, pool=None, slots=None, n_teams=None):
    """Puts p['rk'] on every player in the page data and the search pool. Returns how many were ranked."""
    if slots is None:
        import league as L
        slots = dict(L.SLOTS)
    n_teams = n_teams or max(1, len(site_data.get("teams", [])) or 10)
    starters = {"F": n_teams * (slots.get("F", 9) + slots.get("UTIL", 1)),
                "D": n_teams * slots.get("D", 5), "G": n_teams * slots.get("G", 2)}

    by_id, copies = {}, {}
    for lst in _lists(site_data, pool):
        for p in lst:
            pid = p.get("id")
            if pid is None:
                continue
            copies.setdefault(pid, []).append(p)
            if pid not in by_id:
                by_id[pid] = p
    # only players there is something to go on: a projection or games played, and a real NHL team
    pl = [p for p in by_id.values() if p.get("grp") in GROUPS and p.get("tm") not in (None, "?", "FA")
          and ((p.get("out") or 0) > 0 or (p.get("gp") or 0) > 0)]
    share = _gshare([p for p in pl if p["grp"] == "G"])

    rk = {}
    for g in GROUPS:
        grp = [p for p in pl if p["grp"] == g]
        val = sorted(grp, key=lambda p: (-value(p, share.get(p["id"])), -(p.get("gp") or 0), p.get("n", "")))
        szn = sorted(grp, key=lambda p: (-((p.get("ppg") or 0) * (p.get("gp") or 0)), p.get("n", "")))
        srank = {p["id"]: i + 1 for i, p in enumerate(szn)}
        pos_n, pos_seen = {}, {}
        for p in val:
            pos_n[p.get("pos")] = pos_n.get(p.get("pos"), 0) + 1
        for i, p in enumerate(val):
            pos_seen[p.get("pos")] = pos_seen.get(p.get("pos"), 0) + 1
            rk[p["id"]] = {"g": i + 1, "gn": len(val), "p": pos_seen[p.get("pos")], "pn": pos_n[p.get("pos")],
                           "s": srank[p["id"]], "t": tier(i + 1, n_teams, starters[g])}
            if g == "G":
                rk[p["id"]]["sh"] = round(share.get(p["id"], 0), 2)     # share of his team's starts, for the list
    for pid, r in rk.items():
        for p in copies.get(pid, []):
            p["rk"] = r
    return len(rk)
