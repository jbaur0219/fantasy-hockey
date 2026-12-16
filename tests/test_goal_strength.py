"""The game page's Goals list tags each goal's strength (PP, SH, EN, PS) and its points chip counts power-play and
short-handed points (app.js gmStr / lvPP / lvSH, run through node). 2026-12-16: Rantanen's power-play goal at DAL had no tag."""
import json
import shutil
import subprocess

import pytest

from test_matchup_after_game import _js

node = pytest.mark.skipif(not shutil.which("node"), reason="node isn't installed")


def tag(play):
    js = _js(["lvSH", "lvPP", "gmStr"], []) + """
var I=JSON.parse(require('fs').readFileSync(0,'utf8'));var r=gmStr(I);process.stdout.write(JSON.stringify(r?r[0]:null));"""
    r = subprocess.run(["node", "-e", js], input=json.dumps(play), capture_output=True, text=True, check=True)
    return json.loads(r.stdout)


@node
@pytest.mark.parametrize("st,want", [
    ({"text": "Power Play", "abbreviation": "power-play"}, "PP"),
    ({"abbreviation": "power-play"}, "PP"),
    ({"text": "Shorthanded", "abbreviation": "short-handed"}, "SH"),
    ({"text": "Empty Net", "abbreviation": "empty-net"}, "EN"),
    ({"text": "Penalty Shot", "abbreviation": "penalty-shot"}, "PS"),
    ({"text": "Even Strength", "abbreviation": "even-strength"}, None),
])
def test_strength_tag(st, want):
    assert tag({"scoringPlay": True, "strength": st, "text": "Mikko Rantanen Goal (12) Wrist Shot"}) == want


@node
def test_tag_from_play_text_when_strength_missing():
    assert tag({"scoringPlay": True, "text": "Mikko Rantanen Power Play Goal (12) Wrist Shot"}) == "PP"
