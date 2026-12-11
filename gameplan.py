#!/usr/bin/env python3
"""
GAME PLAN data (READ-ONLY): the one move plan (from core.py) plus what the Game plan page shows around it:
the day-by-day lineup table before and after the plan, the best stream targets, and the matchup it leads to.
"""
import analyze as A
import dashboard as D
import league as L
import planner as PL
import starters as S
import streams as STR

INF = STR.INF
TARGETS_F, TARGETS_D, TARGETS_G = 6, 6, 4


def _counts(active):
    """Lineup slots that have a player with a game today. UTIL is filled by the best leftover skater."""
    S_ = L.SLOTS
    out = {}
    for g in ("F", "D", "G"):
        out[g] = min(S_[g], sum(1 for gg, v in active if gg == g and v > 0))
    extra = max(0, sum(1 for gg, v in active if gg == "F" and v > 0) - S_["F"])
    extra += max(0, sum(1 for gg, v in active if gg == "D" and v > 0) - S_["D"])
    out["U"] = min(S_["UTIL"], extra)
    return out


def _day_rows(entries, ndays, days, game_fn):
    rows = []
    for d in range(ndays):
        act = STR._active(entries, d)
        c = _counts(act)
        open_slots = sum(L.SLOTS[g] - c[g] for g in ("F", "D", "G")) + (L.SLOTS["UTIL"] - c["U"])
        rows.append({"day": days[d], "pts": round(STR.day_value(act), 1), "f": c["F"], "d": c["D"], "g": c["G"],
                     "u": c["U"], "open": open_slots})
    return rows


def build(cfg, data, league, standings, now_ms, site_data, prev=None):
    """The one plan (core.py), plus the before/after day table, stream targets and the matchup it leads to."""
    import core as C
    sp = data["roster"].get("scoringPeriodId", 1)
    abbr, games = D.schedule_maps(data["schedules"])
    m = site_data.get("matchup")
    ndays = max(1, min(int(m["days_left"]) if m else 7, D.MAX_DAYS))
    game = STR.make_game_fn(abbr, games, sp, now_ms)
    starters = S.STATE["by_team"]
    days = D.day_clock_games(games, sp, ndays, now_ms)["labels"]
    bg = PL.budget(league, cfg["team"])                    # this league's own weekly add limit, not a fixed 7
    used, moves_left = bg["used"], bg["left"]
    nxt = C.team_games(games, abbr, sp + ndays, 7)
    import longterm as LT
    # the long-term cost of each drop starts after next week: next week itself is scored in the plan (core.NEXT_W)
    fut = LT.future_games(games, abbr, sp + ndays + (C.NEXT_DAYS if C.NEXT_W > 0 else 0))

    import keep as KP
    import roles as R
    lh = R.health()["state"]
    cautious = lh == "missing"                           # no line data at all: don't invent new moves without roles
    healthy = lh == "live" or (lh == "cached" and (R.STATE["cache_age_h"] or 0) <= 24)
    mp = (league.get("status") or {}).get("currentMatchupPeriod")
    kept = KP.load(mp)
    pend = [c for c in site_data.get("pending") or [] if c.get("add") is not None]   # claims already in with ESPN
    risk = None
    irf = D.ir_free(league, site_data["mine"])
    room_out = set()
    try:                                                 # players back from IR and who makes room (core.room_plan)
        room_out = C.room_out_ids(site_data["mine"], site_data["fas"], game, ndays, standings, starters, fut,
                                  ir_free=irf, pending=pend, keep_ids=kept)
    except Exception as e:
        print(f"  IR room read skipped ({type(e).__name__}: {e})")
    cats_lg = bool(L.cats())                             # categories / roto: the week's weights already chase or punt
    solo = bool(m and m.get("solo"))                    # roto / total points: no opponent this week
    if m and not cats_lg and not solo:                   # each category, so the points lead/behind read is skipped
        try:                                             # the matchup as it stands before any move (core.SAFE_WIN)
            opp0 = next((t for t in site_data.get("teams", []) if t["id"] == m.get("opp_id")), None)
            r0 = C.matchup_projection(site_data["mine"], opp0["players"] if opp0 else [], game, ndays, standings,
                                      starters, m["me_now"], m["opp_now"], pending=pend, fas=site_data["fas"],
                                      room_out=room_out)
            risk = {"lead": r0["proj_me"] - r0["proj_opp"], "sd": r0["sd"], "p": r0["p_win"],
                    "p_show": m.get("p_win", r0["p_win"])}     # notes quote the number Today shows
            try:                                         # what the opponent can still add by streaming (scout.py)
                import math
                import scout as SCT
                ob = D.move_budget(league, m.get("opp_id"), days_left=PL.DAYS_LEFT["n"])
                up, picks = SCT.opponent_upside(opp0["players"] if opp0 else [], site_data["fas"], game, ndays,
                                                None if ob.get("unlimited") else ob["left"], ob.get("per_day"))
                if up:
                    share = C.OPP_STREAM_SHARE
                    risk["lead"] -= share * up
                    risk["sd"] = math.sqrt(risk["sd"] ** 2 + share * sum(s["g"] for s in picks) * D.SKATER_SD ** 2)
                    risk["p"] = D.clamp(D.norm_cdf(risk["lead"] / risk["sd"]), 0.01, 0.99)
                risk["opp_up"] = up
                print(f"  opponent could stream +{up} ({len(picks)} adds left used); "
                      f"win chance for the plan's risk read {risk['p']:.0%} (shown {risk['p_show']:.0%})")
            except Exception as e:
                print(f"  opponent streaming read skipped ({type(e).__name__}: {e})")
        except Exception as e:
            print(f"  matchup risk check skipped ({type(e).__name__}: {e})")
    # no matchup this period (a playoff bye, knocked out, or the season is over): nothing added scores for you this
    # week, so the plan spends no moves (2026-12-10: a bye week still listed two streams with "Do all 2 in ESPN")
    res = C.plan(site_data["mine"], site_data["fas"], game, ndays, days, standings, starters, moves_left if m else 0, fut, prev=prev,
                 only_prev=cautious, keep_ids=kept, healthy=healthy, ir_free=irf,
                 per_day=bg.get("per_day"), pending=pend, risk=risk, tail=True)
    _, _, pool = C.build_inputs(site_data["mine"], site_data["fas"], game, ndays, standings, starters, pending=pend)
    before_rows = _day_rows(res["ents0"], ndays, days, game)     # the roster after any IR return (no move used)
    after_rows = _day_rows(res["ents"], ndays, days, game)
    taken = {mv["add"]["id"] for mv in res["moves"]}

    def target(x):
        p = x["p"]
        first = next((i for i in range(ndays) if x["v"][i] > 0), None)
        return {"id": p["id"], "n": p["n"], "pos": p["pos"], "tm": p["tm"], "grp": x["g"],
                "role": STR._role_text(p), "total": round(sum(x["v"]), 1),
                "games": sum(1 for i in range(ndays) if x["v"][i] > 0),
                "first": days[first] if first is not None else "", "waiver": x["waiver"], "taken": p["id"] in taken}

    ranked = sorted(pool, key=lambda x: -sum(x["v"]))
    plan = {"base": res["base"], "total": res["total"], "gain": res["gain"], "moves": res["moves"],
            "activate": res.get("activate") or [],
            "before": before_rows, "after": after_rows,
            "targets": {g: [target(x) for x in ranked if x["g"] == g][:k]
                        for g, k in (("F", TARGETS_F), ("D", TARGETS_D), ("G", TARGETS_G))},
            "small": res.get("small", []),
            "no_matchup": not m, "moves_left": moves_left, "limit": bg["limit"], "used_known": bg["used_known"], "moves_used": used,
            "unlimited": bg["unlimited"], "limit_known": bg["known"], "season_left": bg["season_left"],
            "pending": [{"add": c["add"], "drop": c.get("drop"), "add_n": c.get("add_n"), "drop_n": c.get("drop_n"),
                         "add_tm": c.get("add_tm"), "this_week": c.get("this_week")} for c in pend],
            "next_games": nxt, "fut": fut, "fut_days": LT.HORIZON_DAYS, "fut_po": 1 if LT.PLAYOFF["days"] else 0, "cautious": cautious, "mp": mp, "kept": sorted(kept), "healthy": healthy}
    plan["unused"] = max(0, moves_left - len(plan["moves"]))
    plan["ir_free"] = D.ir_free(league, site_data["mine"])
    if solo:                                             # no opponent: no win chance, just the week's plan
        plan["matchup"] = {"solo": True, "me_now": round(m["me_now"], 1), "proj_me": round(m["proj_me"], 1),
                           "days_left": m["days_left"]}
    elif m and cats_lg:                                  # categories: the score and odds are categories (dashboard)
        import cats as CT
        by_id = {p["id"]: p for p in site_data["mine"] + site_data["fas"]}
        swaps = []
        for mv in plan["moves"]:                         # what each move adds, in each category, in games that count
            x, y = by_id.get(mv["add"]["id"]) or {}, by_id.get(mv["drop"]["id"]) or {}
            swaps.append((x.get("cr"), x.get("grp"), mv.get("ca", mv.get("ga", 0)),
                          {} if mv.get("ir") else y.get("cr"), y.get("grp"), mv.get("cd", mv.get("gd", 0))))
        aft = None if m.get("over") or not swaps else CT.after_moves(swaps)
        plan["matchup"] = {"opp": m.get("opp_name"), "me_now": m["me_now"], "opp_now": m["opp_now"],
                           "proj_me": m["proj_me"], "proj_opp": m["proj_opp"], "p_win": round(m["p_win"], 3),
                           "p_win_after": aft[1] if aft else None, "cats_after": aft[0] if aft else None,
                           "days_left": m["days_left"]}
    elif m:
        # one projection model for the whole site: same daily-lineup values as the plan, for both teams
        opp = next((t for t in site_data.get("teams", []) if t["id"] == m.get("opp_id")), None)
        try:
            sgame = STR.make_game_fn(abbr, games, sp, now_ms, scoring=True)   # tonight's unstarted games still score
            pr = C.matchup_projection(site_data["mine"], opp["players"] if opp else [], sgame, ndays, standings, starters,
                                      m["me_now"], m["opp_now"], pending=pend, fas=site_data["fas"], room_out=room_out)
            m.update({"proj_me": pr["proj_me"], "proj_opp": pr["proj_opp"], "sd": pr["sd"]})
            if not m.get("over"):          # no NHL games left: the result is decided (dashboard), not a 99% guess
                m["p_win"] = pr["p_win"]
        except Exception as e:
            print(f"  matchup projection kept the old model ({type(e).__name__}: {e})")
        plan["matchup"] = {"opp": m.get("opp_name"), "me_now": round(m["me_now"], 1), "opp_now": round(m["opp_now"], 1),
                           "proj_me": round(m["proj_me"], 1), "proj_opp": round(m["proj_opp"], 1),
                           "p_win": round(m["p_win"], 3), "p_win_after": None if m.get("over") else C.win_after(m, plan["gain"]),
                           "days_left": m["days_left"]}
    return plan
