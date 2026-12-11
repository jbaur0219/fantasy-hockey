"""Autopilot must make exactly the lineup changes Today's To do shows: autopilot.py is a port of app.js's tdFixes for one
day. These tests run BOTH on the same random rosters (app.js through node, when node is installed) and check they agree,
plus a few hand-made cases."""
import json
import random
import re
import shutil
import subprocess
from pathlib import Path

import pytest

import autopilot as AP

ROOT = Path(__file__).resolve().parents[1]
NOW = 1796000000000                                  # a Sunday morning, Eastern
DAY = AP.et_date(NOW)
PREV, NEXT = AP.et_date(NOW - 864e5), AP.et_date(NOW + 864e5)
JS_FUNCS = ["nyIso", "lvAb", "gmLine", "injLabel", "rdLineup", "rdKnown", "rdPosN", "rdHasPos", "rdPos", "rdFitsPos", "rdOpenF", "rdSl", "rdMine", "rdT", "rdGame", "rdLv", "rdState", "rdFixes",
            "tdSwap", "tdVal", "tdWin", "tdGoalies", "wkly", "tdFixes", "ewLuOK"]
JS_VARS = ["INJ_TXT", "BAD", "TD_GW", "TD_SWAP", "LV_AL", "WL_C"]


def _js_source():
    src = (ROOT / "web" / "app.js").read_text(encoding="utf-8")
    out = []
    for v in JS_VARS:
        m = re.search(r"^var " + v + r"=.*?;$", src, re.M)
        out.append(m.group(0))
    for f in JS_FUNCS:
        i = src.index("\nfunction " + f + "(") + 1
        depth, j, started = 0, i, False
        while True:
            c = src[j]
            if c == "{":
                depth += 1
                started = True
            elif c == "}":
                depth -= 1
                if started and depth == 0:
                    break
            j += 1
        out.append(src[i:j + 1])
    return "\n".join(out)


def player(pid, grp, slot, tm, out, inj="ACTIVE", ns=None):
    pos = {"F": "C", "D": "D", "G": "G"}[grp]
    return {"id": pid, "n": f"First Last{pid}", "grp": grp, "pos": pos, "slot": slot, "tm": tm, "out": out, "inj": inj,
            "ns": ns}


def league(mine, games, wins=None, vals=None, si=1, fl=True, moves=()):
    """D for a 3-day matchup whose middle day is today (si). games: {team: start_ms or None} for today."""
    dates = [PREV, DAY, NEXT]
    ws = {tm: [0, ([g, "OPP", 1] if g else 0), 0] for tm, g in games.items()}
    S = {"dates": dates, "today": si, "sp0": 62, "ws": ws, "tn": {}, "labels": ["Sun", "Mon", "Tue"]}
    if fl:
        S["fl"] = {str(si): {str(p["id"]): p["slot"] for p in mine}}
    W = [{"id": p["id"], "v": [(vals or {}).get(p["id"]), None], "w": [(wins or {}).get(p["id"]), None]}
         for p in mine]
    return {"sb": S, "mine": mine, "teams": [{"id": 1, "me": True, "name": "Mine"}],
            "clock": {"dates": [DAY, NEXT]}, "streams": {"whatif": {"mine": W}},
            "rules": {"lineup": {"F": 3, "D": 2, "UTIL": 1, "G": 2}}, "gameplan": {"moves": list(moves)}}


def py_fixes(D):
    si = AP.today_index(D, NOW)
    d = AP.Day(D, si, NOW)
    drop = {m["drop"]["id"] for m in D["gameplan"]["moves"] if m.get("t") == d.fi and m.get("drop")}
    return [[x["b"]["id"], x["a"]["id"] if x.get("a") else None, x.get("empty") if not x.get("a") else None]
            for x in AP.td_fixes(d) if x["b"]["id"] not in drop and AP.lu_ok(d, x)]


def js_fixes(cases):
    harness = _js_source() + """
var input=JSON.parse(require('fs').readFileSync(0,'utf8')),res=[];
Date.now=function(){return input.now;};
input.cases.forEach(function(D0){
  D=D0;var S=D.sb,si=S.dates.indexOf(input.day),fi=D.clock.dates.indexOf(S.dates[si]),dropT={};
  (D.gameplan.moves||[]).forEach(function(m){if(m.t===fi&&m.drop)dropT[m.drop.id]=1;});
  res.push(tdFixes(si,S).filter(function(x){return !dropT[x.b.id]&&ewLuOK(x,si,S);})
    .map(function(x){return [x.b.id,x.a?x.a.id:null,x.a?null:(x.empty||null)];}));
});
process.stdout.write(JSON.stringify(res));
"""
    js = "var D;\n" + harness
    r = subprocess.run(["node", "-e", js], input=json.dumps({"now": NOW, "day": DAY, "cases": cases}),
                       capture_output=True, text=True, check=True)
    return json.loads(r.stdout)


def random_case(rng):
    teams = [f"T{i}" for i in range(8)]
    games = {tm: (NOW + rng.choice([-3600e3, 3600e3, 7200e3]) if rng.random() < 0.6 else None) for tm in teams}
    mine, pid = [], 1
    slots = ["F"] * 3 + ["D"] * 2 + ["UTIL"] + ["G"] * 2
    rng.shuffle(slots)
    for sl in slots[:rng.randint(5, 8)]:                 # some spots may stay open
        grp = "F" if sl in ("F", "UTIL") and rng.random() < 0.7 else ("D" if sl != "G" else "G")
        if sl == "F":
            grp = "F"
        mine.append(player(pid, grp, sl, rng.choice(teams), round(rng.uniform(0, 3), 1),
                           rng.choice(["ACTIVE"] * 6 + ["OUT", "DAY_TO_DAY"]), rng.random() < 0.3 if grp == "G" else None))
        pid += 1
    for _ in range(rng.randint(2, 5)):                   # bench
        grp = rng.choice(["F", "F", "D", "G"])
        mine.append(player(pid, grp, "BN", rng.choice(teams), round(rng.uniform(0, 3), 1),
                           rng.choice(["ACTIVE"] * 6 + ["OUT"]), rng.random() < 0.3 if grp == "G" else None))
        pid += 1
    vals = {p["id"]: round(rng.uniform(0, 4), 2) for p in mine if rng.random() < 0.8}
    wins = {p["id"]: round(rng.uniform(0.3, 0.7), 2) for p in mine if p["grp"] == "G" and rng.random() < 0.7}
    moves = [{"t": 0, "drop": {"id": rng.choice(mine)["id"]}}] if rng.random() < 0.3 else []
    D = league(mine, games, wins, vals, fl=rng.random() < 0.8, moves=moves)
    D["wl"] = {f"{DAY}|{tm}|OPP": round(rng.uniform(0.3, 0.7), 3) for tm in teams if rng.random() < 0.5}
    return D


@pytest.mark.skipif(not shutil.which("node"), reason="node isn't installed")
def test_same_changes_as_the_to_do_list_on_random_rosters():
    rng = random.Random(7)
    cases = [random_case(rng) for _ in range(400)]
    js = js_fixes(cases)
    py = [py_fixes(D) for D in cases]
    bad = [i for i in range(len(cases)) if js[i] != py[i]]
    assert not bad, f"{len(bad)} of {len(cases)} differ; first: js {js[bad[0]]} py {py[bad[0]]}"
    assert sum(1 for x in py if x) > 100            # the cases really exercise changes


def test_bench_player_with_a_game_replaces_a_starter_without_one():
    mine = [player(1, "F", "F", "A", 2.0), player(2, "F", "F", "B", 1.0), player(3, "F", "F", "A", 1.5),
            player(4, "D", "D", "A", 1.0), player(5, "D", "D", "A", 1.0), player(6, "F", "UTIL", "A", 1.0),
            player(7, "G", "G", "A", 3.0), player(8, "G", "G", "A", 3.0), player(9, "F", "BN", "A", 1.8)]
    D = league(mine, {"A": NOW + 3600e3, "B": None})
    req = AP.plan(D, NOW)
    assert req["kind"] == "day" and req["sp"] == 63 and req["autopilot"]
    assert req["moves"] == [{"start": 9, "bench": 2, "spot": None}]
    assert AP.describe(D, req) == "Start Last9 for Last2"


def test_nothing_after_the_games_start_and_never_a_player_the_plan_drops():
    mine = [player(1, "F", "F", "B", 2.0), player(2, "F", "F", "A", 1.0), player(3, "F", "F", "A", 1.5),
            player(4, "D", "D", "A", 1.0), player(5, "D", "D", "A", 1.0), player(6, "F", "UTIL", "A", 1.0),
            player(7, "G", "G", "A", 3.0), player(8, "G", "G", "A", 3.0), player(9, "F", "BN", "A", 1.8)]
    started = league(mine, {"A": NOW - 600e3, "B": None})
    assert AP.plan(started, NOW) is None
    dropped = league(mine, {"A": NOW + 3600e3, "B": None}, moves=[{"t": 0, "drop": {"id": 9}}])
    assert AP.plan(dropped, NOW) is None


def test_a_near_tie_is_left_alone():
    mine = [player(1, "F", "F", "A", 1.0), player(2, "F", "F", "A", 1.0), player(3, "F", "F", "A", 1.0),
            player(4, "D", "D", "A", 1.0), player(5, "D", "D", "A", 1.0), player(6, "F", "UTIL", "A", 1.0),
            player(7, "G", "G", "A", 3.0), player(8, "G", "G", "A", 3.0), player(9, "F", "BN", "A", 1.0)]
    vals = {i: 1.0 for i in range(1, 9)}
    vals[9] = 1.4                                     # +0.4 < TD_SWAP
    assert AP.plan(league(mine, {"A": NOW + 3600e3}, vals=vals), NOW) is None
    vals[9] = 1.6
    assert AP.plan(league(mine, {"A": NOW + 3600e3}, vals=vals), NOW)["moves"][0]["start"] == 9


def test_server_runs_autopilot_only_when_on_and_logs_it(tmp_path, monkeypatch):
    import importlib
    import os
    import sys
    sys.path.insert(0, str(ROOT))
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    import server
    S = importlib.reload(server)
    mine = [player(1, "F", "F", "A", 2.0), player(2, "F", "F", "B", 1.0), player(3, "F", "F", "A", 1.5),
            player(4, "D", "D", "A", 1.0), player(5, "D", "D", "A", 1.0), player(6, "F", "UTIL", "A", 1.0),
            player(7, "G", "G", "A", 3.0), player(8, "G", "G", "A", 3.0), player(9, "F", "BN", "A", 1.8)]
    site = tmp_path / "sites" / "1"
    site.mkdir(parents=True)
    (site / "data.json").write_text(json.dumps(league(mine, {"A": NOW + 3600e3, "B": None})))
    (tmp_path / "live").symlink_to(site)
    sent = []
    monkeypatch.setattr(S, "espn_change", lambda req, who, team=None, cookies=None: sent.append((req, who)) or {"ok": True, "msg": "1 change made."})
    monkeypatch.setattr(S.time, "time", lambda: NOW / 1000)
    S.autopilot_now("morning")
    assert sent == []                                   # off by default
    S.autopilot_save({"on": True, "runs": []})
    S.autopilot_now("morning")
    assert len(sent) == 1 and sent[0][1] == "autopilot" and sent[0][0]["moves"] == [{"start": 9, "bench": 2, "spot": None}]
    st = S.autopilot_state()
    assert st["runs"][-1]["what"] == "Start Last9 for Last2" and st["runs"][-1]["ok"]
    owner = {"name": "jack", "role": "owner"}
    assert S.autopilot_info(owner)["can"] and S.autopilot_info(owner)["on"]
    assert not S.autopilot_info({"name": "pal", "role": "user", "team": 3})["can"]
    assert not S.autopilot_info(None)["can"]
    for _ in range(AP.MAX_SENDS_A_DAY):                 # a safety cap per day
        S.autopilot_now("again")
    assert len(sent) == AP.MAX_SENDS_A_DAY


def test_a_published_betting_line_is_the_win_chance_everywhere():
    """One win chance per game (user, 2026-12-10): the line the build published (D.wl) wins over the stored one."""
    g = player(7, "G", "G", "TB", 3.0)
    D = league([g], {"TB": NOW + 3600e3}, wins={7: 0.55})
    D["wl"] = {f"{DAY}|TB|OPP": 0.6}
    d = AP.Day(D, AP.today_index(D, NOW), NOW)
    assert d.win(g) == 0.6
    D["wl"] = {}
    assert AP.Day(D, AP.today_index(D, NOW), NOW).win(g) == 0.55


def positional(D, rng):
    """Turn a random case into a league with separate C / LW / RW spots (2 of its 3 F spots), random eligibility,
    sometimes a scoring scale."""
    D["rules"]["pos"] = {"C": 1, "LW": 1}
    if rng.random() < 0.5:
        D["rules"]["scale"] = {"sk": rng.choice([0.5, 2.0]), "g": 1.0}
    left = ["C", "LW"]
    fp = {}
    for p in D["mine"]:
        if p["grp"] == "F":
            p["el"] = rng.sample(["C", "LW", "RW"], rng.randint(1, 3))
        if p["slot"] == "F" and left:
            p["ps"] = left.pop(0)
            fp[str(p["id"])] = p["ps"]
    if D["sb"].get("fl") and rng.random() < 0.7:
        D["sb"]["fp"] = {str(D["sb"]["today"]): fp}
    return D


def test_same_changes_as_the_to_do_list_in_c_lw_rw_leagues():
    rng = random.Random(11)
    cases = [positional(random_case(rng), rng) for _ in range(400)]
    js = js_fixes(cases)
    py = [py_fixes(D) for D in cases]
    bad = [i for i in range(len(cases)) if js[i] != py[i]]
    assert not bad, f"{len(bad)} of {len(cases)} differ; first: js {js[bad[0]]} py {py[bad[0]]}"
    assert sum(1 for x in py if x) > 100


def test_a_winger_never_replaces_the_center_in_a_c_spot():
    # 2026-12-11: in a league with separate C / LW / RW spots a lineup tip may only use a spot the player can fill
    mine = [player(1, "F", "F", "B", 0.5), player(2, "F", "F", "A", 2.0), player(3, "F", "F", "A", 2.0),
            player(4, "D", "D", "A", 1.0), player(5, "D", "D", "A", 1.0), player(6, "F", "UTIL", "A", 2.0),
            player(7, "G", "G", "A", 3.0), player(8, "G", "G", "A", 3.0), player(9, "F", "BN", "A", 1.8)]
    mine[0].update(ps="C", el=["C"])
    mine[8].update(el=["LW"])
    D = league(mine, {"A": NOW + 3600e3, "B": None})
    D["rules"]["pos"] = {"C": 1}
    D["sb"]["fp"] = {"1": {"1": "C"}}
    assert AP.plan(D, NOW) is None                  # Last1 has no game, but Last9 can't play center
    mine[8]["el"] = ["C", "LW"]
    assert AP.plan(D, NOW)["moves"] == [{"start": 9, "bench": 1, "spot": None}]


def test_swap_bar_follows_the_scoring_scale():
    mine = [player(1, "F", "F", "A", 1.0), player(2, "F", "F", "A", 1.0), player(3, "F", "F", "A", 1.0),
            player(4, "D", "D", "A", 1.0), player(5, "D", "D", "A", 1.0), player(6, "F", "UTIL", "A", 1.0),
            player(7, "G", "G", "A", 3.0), player(8, "G", "G", "A", 3.0), player(9, "F", "BN", "A", 1.0)]
    vals = {i: 1.0 for i in range(1, 9)}
    vals[9] = 1.6
    D = league(mine, {"A": NOW + 3600e3}, vals=vals)
    assert AP.plan(D, NOW)                           # +0.6 clears 0.5 at the home scale
    D["rules"]["scale"] = {"sk": 2.0, "g": 1.0}
    assert AP.plan(D, NOW) is None                   # ...but not 1.0 in a league that scores twice as much
