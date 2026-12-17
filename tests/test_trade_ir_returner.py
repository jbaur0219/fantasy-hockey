"""A player in an IR slot who comes back counts as a bench skater in trade views (app.js rosterExtra, 2026-12-17).
Before, he counted zero while he sat behind the lineup and in full once a trade moved him into it, so Carlsson for
Heiskanen read +5.1 a week: Robert Thomas, back from IR, took Carlsson's spot and his points looked new."""
import json
import shutil
import subprocess

import pytest

from test_luck_tags_and_promotions import _js
from test_trade_open_spot import FAS, RULES, FNS, p

JS = _js(FNS, ["BAD", "VMODE", "BC", "BENCH_FIT", "RET_SLIP", "RET_GUESS", "FA_REAL"]) + """
var I=JSON.parse(require('fs').readFileSync(0,'utf8'));var D={fas:I.fas,rules:I.rules,gros:I.gros,grosw:17};VMODE='ros';
process.stdout.write(JSON.stringify(I.cases.map(function(c){BC={};return lineupWithFA(c[0],c[1]);})));"""


def run(cases):
    gros = {"T": 3.5 * 17}
    r = subprocess.run(["node", "-e", JS], input=json.dumps({"cases": cases, "fas": FAS, "rules": RULES, "gros": gros}),
                       capture_output=True, text=True, check=True)
    return json.loads(r.stdout)


def team(pid, grp, out, slot="BE", inj="ACTIVE"):
    x = p(pid, grp, out)
    x.update(tm="T", slot=slot, inj=inj)
    return x


@pytest.mark.skipif(not shutil.which("node"), reason="node isn't installed")
def test_ir_returner_moving_into_the_lineup_is_not_a_gain():
    fwd = [team(i, "F", 2.5 - 0.05 * i) for i in range(13)]            # 13 F, the 10th (UTIL) at 2.05
    dee = [team(100 + i, "D", 1.6 - 0.02 * i) for i in range(7)]
    gs = [team(200 + i, "G", 3.0) for i in range(2)]
    back = team(300, "F", 2.2, slot="IR", inj="DAY_TO_DAY")         # back from IR: 2.2 x ~0.92 available, just behind the lineup
    mine = fwd + dee + gs + [back]
    star_d = team(400, "D", 1.7)
    after = [x for x in mine if x["id"] != 5] + [star_d]                # 1-for-1: a 2.25 F for a 1.7 D
    b, a = run([[mine, 1], [after, 1]])
    # the D upgrade (1.7 over a 1.52 starter) minus a forward you can cover: near zero, never several points a week
    assert a - b < 1.5



@pytest.mark.skipif(not shutil.which("node"), reason="node isn't installed")
def test_even_trade_lines_never_say_a_spot_is_freed():
    """1-for-1: no roster spot opens, so the read compares the two players with each other, not with an empty spot
    (user, 2026-12-17: "Losing Carlsson frees a spot worth 3.9 a week more" on Carlsson for Heiskanen)."""
    from test_trade_consolidation import READ, VARS
    from test_trade_open_spot import roster
    js = _js([n for n in dict.fromkeys(READ) if n != "faReal"] + ["faReal"], VARS) + """
var LUCK_GP=12,LUCK_G=4,LUCK_ON=0.6;
var I=JSON.parse(require('fs').readFileSync(0,'utf8'));var D={fas:I.fas,rules:I.rules};
var mine=I.mine,get=I.get.map(function(x){return x.id;}),myAfter=mine.filter(function(x){return I.give.indexOf(x.id)<0;}).concat(I.get);
var b1=lineupWithFA(mine,1),a1=lineupWithFA(myAfter,1);
var h=tlRead({name:'X'},I.give,get,mine,I.get,b1,a1,myAfter,1,a1-b1,-3,0.5,'pts/week');
process.stdout.write(JSON.stringify({h:h,d:a1-b1}));"""
    mine = roster()
    for x in mine:
        x["n"] = "Player %d" % x["id"]
    get = [dict(p(500, "D", 2.1), n="Miro Heiskanen")]
    r = subprocess.run(["node", "-e", js], capture_output=True, text=True, check=True,
                       input=json.dumps({"fas": FAS, "rules": RULES, "mine": mine, "give": [4], "get": get}))
    out = json.loads(r.stdout)
    assert "frees a spot" not in out["h"]
    assert "Heiskanen adds about" in out["h"]
