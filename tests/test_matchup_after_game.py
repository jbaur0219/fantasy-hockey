"""A goal or assist ESPN takes back (or adds) after the game lands on its own line in the score breakdown, not on
"Other scoring" (app.js bdFix / lvGet, run through node). 2026-12-15: Benson's 2nd assist became an own goal."""
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCORING = {"13": 2, "14": 1, "29": 0.1, "31": 0.1, "38": 0.5, "39": 0.5, "22": 1, "9": 1}


def _js(names, var_names):
    src = (ROOT / "web" / "app.js").read_text(encoding="utf-8")
    out = [re.search(r"^var " + v + r"=.*?;$", src, re.M).group(0) for v in var_names]
    for f in names:
        i = src.index("\nfunction " + f + "(") + 1
        depth, j, started = 0, i, False
        while True:
            c = src[j]
            if c == "{":
                depth, started = depth + 1, True
            elif c == "}":
                depth -= 1
                if started and depth == 0:
                    break
            j += 1
        out.append(src[i:j + 1])
    return "\n".join(out)


def run(lines, d, gk=False):
    js = _js(["lvW", "bdFix"], ["BD_FIX_UP", "BD_FIX_DN"]) + """
var I=JSON.parse(require('fs').readFileSync(0,'utf8'));var D={scoring:I.sc};
process.stdout.write(JSON.stringify(bdFix(I.ln,I.d,I.gk)));"""
    r = subprocess.run(["node", "-e", js], input=json.dumps({"sc": SCORING, "ln": lines, "d": d, "gk": gk}),
                       capture_output=True, text=True, check=True)
    return {l["l"]: (l["n"], round(l["pts"], 2)) for l in json.loads(r.stdout)}


BENSON = [{"l": "Goals", "n": 1, "pts": 2}, {"l": "Assists", "n": 2, "pts": 2}, {"l": "Shots on goal", "n": 2, "pts": 0.2},
          {"l": "Hits", "n": 3, "pts": 0.3}, {"l": "Short-handed points", "n": 1, "pts": 0.5}]

node = pytest.mark.skipif(not shutil.which("node"), reason="node isn't installed")


@node
def test_assist_taken_back_lowers_assists():
    out = run(BENSON, -1.0)
    assert out["Assists"] == (1, 1.0) and "Other scoring" not in out
    assert round(sum(v[1] for v in out.values()), 2) == 4.0


@node
def test_assist_and_its_sh_point_taken_back():
    out = run(BENSON, -1.5)
    assert out["Assists"] == (1, 1.0) and "Short-handed points" not in out and "Other scoring" not in out


@node
def test_missed_power_play_point_still_added():
    assert run(BENSON, 0.5)["Power-play points"] == (1, 0.5)


@node
def test_late_assist_added():
    out = run(BENSON[:1], 1.0)
    assert "Other scoring" not in out and sum(v[1] for v in out.values()) == 3.0


@node
def test_no_fit_stays_other_scoring():
    assert run(BENSON, -0.3)["Other scoring"] == (1, -0.3)
    # can't take back an assist he never had
    assert run(BENSON[:1] + BENSON[2:4], -1.0)["Other scoring"] == (1, -1.0)


def dnp(players, bx=True):
    js = _js(["lvAb", "rdLv", "lvDnp"], ["LV_AL"]) + """
var I=JSON.parse(require('fs').readFileSync(0,'utf8'));
var LIVE={ev:[{id:7,st:'post',start:1000,h:{ab:'PIT'},a:{ab:'NYR'}}],pts:I.pts,bx:I.bx?{7:1}:{}};
process.stdout.write(JSON.stringify(I.ps.map(function(p){return !!lvDnp(p,[1000]);})));"""
    pts = {"1": {"g": 7, "gk": 1, "c": {"sa": 30, "toi": 3600}}, "2": {"g": 7, "gk": 1, "c": {"sa": 0, "toi": 0}},
           "3": {"g": 7, "c": {"toi": 900}}}
    ps = [{"id": i, "tm": "PIT"} for i in (1, 2, 3, 4)]
    r = subprocess.run(["node", "-e", js], input=json.dumps({"pts": pts, "ps": ps, "bx": bx}), capture_output=True,
                       text=True, check=True)
    return json.loads(r.stdout)


@node
def test_goalie_who_sat_did_not_play():
    # started in net, backup listed with no shots or time, skater who played, player missing from the box score
    assert dnp(None) == [False, True, False, True]
    # box score not read yet: never guess
    assert dnp(None, bx=False) == [False, False, False, False]
