"""Fixes from the Dec 16 overnight bug sweep (every screen at iPhone width, light and dark).

- League > Matchups cards ran past the right edge on a 375 px iPhone (mini, SE): a card's body grid let its one column
  grow to the widest line inside it. Every card body now holds its column to the card's width.
- The matchup sheet broke "Back Dec 5" into "Back Dec" and a lone "5".
- The game page named a power-play goal's scorer "Mitch Marner Power Play" (ESPN writes "... Power Play Goal (9)").
- When the week is over, the line under Today's scoreboard repeated the score rounded ("Final 78 - 55" under 77.5 - 55.3).
"""
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from test_matchup_after_game import _js

ROOT = Path(__file__).resolve().parents[1]
node = pytest.mark.skipif(not shutil.which("node"), reason="node isn't installed")


def js(names, var_names, body, data):
    r = subprocess.run(["node", "-e", _js(names, var_names) + "\nvar I=JSON.parse(require('fs').readFileSync(0,'utf8'));" + body],
                       input=json.dumps(data), capture_output=True, text=True, check=True)
    return json.loads(r.stdout)


def test_every_card_body_keeps_its_column_inside_the_card():
    css = (ROOT / "web" / "app.css").read_text(encoding="utf-8")
    rule = re.search(r"\.card>\.cbody,\.card\.collapsible\.closed>\.cbody\{([^}]*)\}", css).group(1)
    assert "grid-template-columns:minmax(0,1fr)" in rule


@node
@pytest.mark.parametrize("text,who,tag_free", [
    ("Mitch Marner Power Play Goal (9) Wrist Shot, assists: Mark Stone", "Mitch Marner", True),
    ("Jack Eichel Short Handed Goal (4) Snap Shot, unassisted", "Jack Eichel", True),
    ("Brady Tkachuk Shorthanded Goal (7) Backhand", "Brady Tkachuk", True),
    ("Leon Draisaitl Empty Net Goal (20), assists: Connor McDavid", "Leon Draisaitl", True),
    ("Jason Robertson Goal (11) Snap Shot, assists: Mikko Rantanen", "Jason Robertson", True),
])
def test_goal_scorer_name_has_no_strength_words(text, who, tag_free):
    g = js(["gmGoalText"], [], "process.stdout.write(JSON.stringify(gmGoalText(I.t,false)));", {"t": text})
    assert g["who"] == who


@node
def test_return_date_stays_on_one_line():
    body = """var p={inj:'OUT',ret:I.ret};process.stdout.write(JSON.stringify(retTxt(p)));"""
    names = ["nyIso", "isoMs", "retDays", "retTxt"]
    out = subprocess.run(["node", "-e", "Date.now=function(){return Date.UTC(2026,10,21,17)};" + _js(names, ["RET_MO"]) +
                          "\nvar RET_WD=['Sun','Mon','Tue','Wed','Thu','Fri','Sat'],RET_WDL=[];"
                          "\nvar I=JSON.parse(require('fs').readFileSync(0,'utf8'));" + body],
                         input=json.dumps({"ret": "2026-12-05"}), capture_output=True, text=True, check=True).stdout
    t = json.loads(out)
    assert t == "Back Dec 5"
    assert " " not in t


@node
def test_final_line_reads_like_the_score():
    got = js(["f", "sbFt"], [], "process.stdout.write(JSON.stringify([sbFt({over:1},77.5),sbFt({over:1},55.3),sbFt({},119.4),sbFt({},88.6)]));", {})
    assert got == ["77.5", "55.3", "119", "89"]
