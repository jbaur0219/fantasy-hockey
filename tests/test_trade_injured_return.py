"""Trades count an injured player from his expected return, never as zero all season (app.js availFrac / plays,
2026-12-16: an OUT Vasilevskiy would have looked free to trade away). Week views (VMODE '') are unchanged."""
import datetime
import json
import shutil
import subprocess

import pytest

from test_luck_tags_and_promotions import _js
from test_trade_open_spot import FNS, FAS, RULES, p, roster


def run(cases, mode):
    js = _js(FNS, ["BAD", "VMODE", "BC", "BENCH_FIT", "RET_SLIP", "RET_GUESS", "FA_REAL"]) + """
var I=JSON.parse(require('fs').readFileSync(0,'utf8'));var D={fas:I.fas,rules:I.rules,gros:I.gros,grosw:16};
VMODE=I.mode;
process.stdout.write(JSON.stringify(I.cases.map(function(c){BC={};return lineupWithFA(c,1);})));"""
    gros = {"T": 56}                                        # 16 weeks x 3.5 games
    r = subprocess.run(["node", "-e", js], input=json.dumps({"cases": cases, "fas": FAS, "rules": RULES,
                                                            "gros": gros, "mode": mode}),
                       capture_output=True, text=True, check=True)
    return json.loads(r.stdout)


def ny_in(days):
    return (datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=-5))).date()
            + datetime.timedelta(days=days)).isoformat()


def team(inj=None, ret=None, zero=False):
    r = roster()
    for x in r:
        x["tm"] = "T"
    if zero:
        r[-1]["out"] = 0                                    # the same goalie, worth nothing (still holds his spot)
    if inj:
        r[-1].update(inj=inj, ret=ret)                      # a 3.0 goalie
    return r


@pytest.mark.skipif(not shutil.which("node"), reason="node isn't installed")
def test_out_goalie_counts_from_his_return_in_trades():
    healthy, back_soon, back_late, season, no_date = run(
        [team(), team("OUT", ny_in(1)), team("OUT", ny_in(56)), team("OUT", "season"), team("OUT")], "ros")
    full = healthy - season                                   # what he is worth over the rest of the season
    assert full > 4
    assert healthy - back_soon < 0.05 * full                  # back tomorrow: nearly full value, not zero
    assert back_late - season == pytest.approx(0.5 * full, rel=0.25)   # back in 8 of 16 weeks: about half
    assert season < no_date < back_soon                       # no date: a 2-week guess


@pytest.mark.skipif(not shutil.which("node"), reason="node isn't installed")
def test_week_views_still_drop_an_out_player():
    (out_week,) = run([team("OUT", ny_in(1))], "")
    (season,) = run([team("OUT", "season")], "ros")
    (healthy,) = run([team()], "")
    assert out_week < healthy
    (healthy_ros,) = run([team()], "ros")
    assert healthy - out_week == pytest.approx(healthy_ros - season, rel=0.01)   # week view: OUT counts nothing


@pytest.mark.skipif(not shutil.which("node"), reason="node isn't installed")
def test_injured_players_keep_the_trade_finder_fast():
    """2026-12-17: a Trade finder team took ~20 s because every value of an injured player built a new date formatter
    (nyIso). 300 lineups with three injured players took ~7 s before the fix; now well under one."""
    js = _js(FNS, ["BAD", "VMODE", "BC", "BENCH_FIT", "RET_SLIP", "RET_GUESS", "FA_REAL"]) + """
var I=JSON.parse(require('fs').readFileSync(0,'utf8'));var D={fas:I.fas,rules:I.rules,gros:{T:56},grosw:16};
VMODE='ros';var t0=Date.now(),v=0;for(var i=0;i<300;i++){BC={};v+=lineupWithFA(I.r,2);}
var a=nyIso(),b=new Intl.DateTimeFormat('en-CA',{timeZone:'America/New_York',year:'numeric',month:'2-digit',day:'2-digit'}).format(new Date());
process.stdout.write(JSON.stringify({ms:Date.now()-t0,same:a===b,again:nyIso(Date.UTC(2026,0,1,12))}));"""
    r = team()
    for i in (3, 14, 20):
        r[i].update(inj="OUT", ret=ny_in(10))
    out = json.loads(subprocess.run(["node", "-e", js], input=json.dumps({"r": r, "fas": FAS, "rules": RULES}),
                                    capture_output=True, text=True, check=True).stdout)
    assert out["same"] and out["again"] == "2026-01-01"
    assert out["ms"] < 1500
