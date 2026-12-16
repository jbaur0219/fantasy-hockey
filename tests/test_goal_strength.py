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
    ({"id": "702"}, "PP"),
    ({"id": "703"}, "SH"),
    ({"id": "701"}, None),
])
def test_strength_tag(st, want):
    assert tag({"scoringPlay": True, "strength": st, "text": "Mikko Rantanen Goal (12) Wrist Shot"}) == want


@node
def test_tag_from_play_text_when_strength_missing():
    assert tag({"scoringPlay": True, "text": "Mikko Rantanen Power Play Goal (12) Wrist Shot"}) == "PP"


def fixed(sm):
    js = _js(["lvSH", "lvPP", "gmStr", "lvPPFix"], []) + """
var I=JSON.parse(require('fs').readFileSync(0,'utf8'));lvPPFix(I);
process.stdout.write(JSON.stringify(I.plays.filter(function(p){return p.scoringPlay;}).map(function(p){var r=gmStr(p);return r?r[0]:null;})));"""
    r = subprocess.run(["node", "-e", js], input=json.dumps(sm), capture_output=True, text=True, check=True)
    return json.loads(r.stdout)


def box(dal_ppg, wsh_ppg=0):
    return {"teams": [{"team": {"id": "25"}, "statistics": [{"name": "powerPlayGoals", "displayValue": str(dal_ppg)}]},
                      {"team": {"id": "23"}, "statistics": [{"name": "powerPlayGoals", "displayValue": str(wsh_ppg)}]}]}


def goal(team, sid="701"):
    return {"scoringPlay": True, "team": {"id": team}, "period": {"number": 1}, "strength": {"id": sid}, "text": "X Goal (1) Wrist Shot"}


@node
def test_box_score_marks_the_only_unmarked_goal():
    # Rantanen at DAL, 2026-12-16: DAL's only goal, DAL 1 power-play goal, play itself not marked
    assert fixed({"plays": [goal("25", None)], "boxscore": box(1)}) == ["PP"]


@node
def test_box_score_leaves_ambiguous_goals_alone():
    assert fixed({"plays": [goal("25", None), goal("25", None)], "boxscore": box(1)}) == [None, None]


@node
def test_box_score_fills_the_rest_once_others_are_marked():
    assert fixed({"plays": [goal("25", "702"), goal("25", None), goal("23", None)], "boxscore": box(2)}) == ["PP", "PP", None]
