"""Trade values count the whole roster in daily leagues (app.js rosterExtra, 2026-12-16): bench skaters score for most
of their games, and a roster spot a trade opens is a streaming spot, not zero. Weekly-lineup leagues are unchanged."""
import json
import shutil
import subprocess

import pytest

from test_luck_tags_and_promotions import _js

FNS = ["isInj", "okP", "nyIso", "isoMs", "retDays", "availFrac", "plays", "wkly", "dynPg", "val", "lnPick", "lineup", "topFA", "repFA", "lineupWithFA", "rosCap", "lineupIds",
       "repPg", "streamVal", "repLv", "rosterExtra", "faReal"]


def run(cases, fas, rules=None):
    js = _js(FNS, ["BAD", "VMODE", "BC", "BENCH_FIT", "RET_SLIP", "RET_GUESS", "FA_REAL"]) + """
var I=JSON.parse(require('fs').readFileSync(0,'utf8'));var D={fas:I.fas,rules:I.rules};
process.stdout.write(JSON.stringify({s:streamVal(),v:I.cases.map(function(c){BC={};return lineupWithFA(c[0],c[1]);})}));"""
    r = subprocess.run(["node", "-e", js], input=json.dumps({"cases": cases, "fas": fas, "rules": rules}),
                       capture_output=True, text=True, check=True)
    return json.loads(r.stdout)


def p(pid, grp, out):
    return {"id": pid, "grp": grp, "out": out, "g7": 3.5, "inj": "ACTIVE", "slot": "BE"}


FAS = [p(900 + i, g, 1.5 - 0.05 * i) for g in "FDG" for i in range(10)]   # typical (ranks 6-9) ~1.2-1.35 a game
RULES = {"lineup": {"F": 9, "D": 5, "UTIL": 1, "G": 2}, "bench": 5}


def roster():
    """22 players: 13 F (2.5 down to 1.3), 7 D, 2 G."""
    return ([p(i, "F", 2.5 - 0.1 * i) for i in range(13)] + [p(100 + i, "D", 2.0 - 0.1 * i) for i in range(7)]
            + [p(200 + i, "G", 3.0) for i in range(2)])


@pytest.mark.skipif(not shutil.which("node"), reason="node isn't installed")
def test_open_spot_is_a_streaming_spot_and_bench_counts():
    full = roster()
    full[12]["out"] = 0.8                 # a bench body who barely scores
    star = p(50, "F", 2.7)
    weak_bench = 12
    give_weak = [x for x in full if x["id"] not in (0, weak_bench)] + [star]
    give_good = [x for x in full if x["id"] not in (0, 10)] + [star]      # 11th forward, 1.5 a game, on the bench
    out = run([[full, 1], [give_weak, 2], [give_good, 2]], FAS, RULES)
    s, (base, weak, good) = out["s"], out["v"]
    assert s == pytest.approx(4 * 1.175 * 0.7)              # 4 games x a typical free agent (ranks 6-9) x 0.7
    # Old model: both deals = +0.7 (2.7 for 2.0, the bench player counted nothing). Now giving a weak bench body for a
    # streaming spot is a gain, giving a useful bench skater costs more.
    assert weak - base > 0.7 + 0.5
    assert good < weak


@pytest.mark.skipif(not shutil.which("node"), reason="node isn't installed")
def test_over_the_limit_drops_the_lowest_bench_skater():
    full = roster()
    extra = p(60, "F", 1.0)
    a, b = run([[full, 0], [full + [extra], 0]], FAS, RULES)["v"]
    assert a == pytest.approx(b)


@pytest.mark.skipif(not shutil.which("node"), reason="node isn't installed")
def test_weekly_lineup_league_unchanged():
    full = roster()
    short = [x for x in full if x["id"] != 12]
    w = dict(RULES, weekly=1)
    a, b = run([[full, 0], [short, 0]], FAS, w)["v"]
    assert a == pytest.approx(b)                              # a bench player and an open spot count nothing there
