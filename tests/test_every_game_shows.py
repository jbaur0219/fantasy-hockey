"""Every NHL game of the day must have a tile in Today's Tonight row (user, 2026-12-11).

NYI at CAR was live in the 1st period and missing from the app: the row kept only games with one of your players or one
of your opponent's starters, and hid itself entirely on a night none of yours played. Live refreshes also only ran for
games with your players, so another live game's score would have frozen."""
from test_weekly_lineups import _js

STUBS = r"""
var LIVE = {ev: [], tm: null}, D = {mine: [{id: 1, n: 'A B', tm: 'Edm', slot: 'C'}]}, NOW = 1e12, WAIT = null;
Date.now = function(){ return NOW; };
function lvMe(){ return D.mine; } function lvOpp(){ return []; }
function lvTile(e){ return '[' + e.id + ']'; } function lvSum(){ return {s: 0, n: 0}; }
function lvPlays(){ return true; } function lvSt(){ return {np: false}; } function f(x){ return String(x); }
function pfN(){ return 'ESPN'; } function lvLater(ms){ WAIT = ms; }
function ev(id, st, h, a, start){ return {id: id, st: st, start: start || NOW, h: {ab: h, sc: 1}, a: {ab: a, sc: 1}}; }
"""
FUNCS = ["lvAb", "lvStarters", "lvIn", "lvHtml", "lvNext"]


def test_every_game_gets_a_tile():
    body = STUBS + r"""
var out = [];
LIVE.ev = [ev('1', 'in', 'CAR', 'NYI'), ev('2', 'pre', 'EDM', 'CGY', NOW + 3600e3), ev('3', 'post', 'BOS', 'TOR')];
out.push(lvHtml());
D.mine = [{id: 9, n: 'X Y', tm: 'Ana', slot: 'C'}];      /* none of yours play tonight */
out.push(lvHtml());
LIVE.ev = []; out.push(lvHtml());
process.stdout.write(JSON.stringify(out));
"""
    res = _js(FUNCS, ["LV_AL"], body)
    for h in res[:2]:
        assert "[1]" in h and "[2]" in h and "[3]" in h, h
    assert res[2] == ""


def test_any_live_game_keeps_refreshing():
    body = STUBS + r"""
LIVE.ev = [ev('1', 'in', 'CAR', 'NYI')];                 /* none of yours in it */
lvNext(); process.stdout.write(JSON.stringify(WAIT));
"""
    assert _js(FUNCS, ["LV_AL"], body) == 45000
