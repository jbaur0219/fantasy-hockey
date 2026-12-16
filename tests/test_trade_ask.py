"""Trade finder: a deal is only suggested when the other manager would plausibly say yes (app.js wouldAsk).
User, 2026-12-13: Benson for Bouchard + Podkolzin was listed as "Leans your way" because a deep team's lineup barely
missed the two players; no manager hands over two good players for one."""
import json
import shutil
import subprocess

import pytest

from test_luck_tags_and_promotions import _js


def ask(deals, fas):
    js = _js(["isInj", "nyIso", "isoMs", "retDays", "availFrac", "dynPg", "val", "repFA", "seenVal", "repLv", "askVal", "wouldAsk"],
             ["BAD", "VMODE", "RET_SLIP", "RET_GUESS", "BC", "ASK_TOL"]) + """
var I=JSON.parse(require('fs').readFileSync(0,'utf8'));var D={fas:I.fas};
process.stdout.write(JSON.stringify(I.deals.map(function(r){return wouldAsk(r);})));"""
    r = subprocess.run(["node", "-e", js], input=json.dumps({"deals": deals, "fas": fas}), capture_output=True,
                       text=True, check=True)
    return json.loads(r.stdout)


def p(pid, grp, out, ppg=None, gp=30):
    return {"id": pid, "grp": grp, "out": out, "ppg": out if ppg is None else ppg, "gp": gp, "g7": 3.5, "inj": "ACTIVE"}


FAS = [p(100 + i, g, 1.5 - 0.05 * i) for g in "FDG" for i in range(10)]


@pytest.mark.skipif(not shutil.which("node"), reason="node isn't installed")
def test_two_good_players_for_one_is_not_suggested():
    benson = p(1, "F", 2.1)
    bouchard = p(2, "D", 2.3, ppg=2.9)        # running hot: his manager sees 2.9 a game
    podkolzin = p(3, "F", 1.9, ppg=2.4)
    even = p(4, "F", 2.15)
    star = p(5, "F", 3.2)
    two_mid = [p(6, "F", 2.0), p(7, "D", 1.9)]
    res = ask([{"give": [benson], "get": [bouchard, podkolzin]},
               {"give": [benson], "get": [even]},
               {"give": two_mid, "get": [star]},
               {"give": [star], "get": two_mid}], FAS)
    assert res == [False, True, False, True]
