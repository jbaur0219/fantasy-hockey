"""Uneven trades (2026-12-16, 5 of Jack's best players for an injured MacKinnon read "I'd take it · Close call"):
free-agent pickups count at FA_REAL of their projection, and Ryft's read never says "I'd take it" on a close call, on an
uneven deal that doesn't clear the bigger bar, or when it leaves a goalie hole."""
import json
import shutil
import subprocess

import pytest

from test_luck_tags_and_promotions import _js
from test_trade_open_spot import FNS, FAS, RULES, p, roster

READ = FNS + ["faReal", "rrRet", "rrConf", "rrCard", "tlRead", "shortName", "f", "esc", "ltRole", "luckTag", "luckOf"]
VARS = ["BAD", "VMODE", "BC", "BENCH_FIT", "RET_SLIP", "RET_GUESS", "FA_REAL", "RET_MO", "RR_IC"]


def verdict(mine, give, get_ps, c1, c2):
    js = _js([n for n in dict.fromkeys(READ) if n != "faReal"] + ["faReal"], VARS) + """
var LUCK_GP=12,LUCK_G=4,LUCK_ON=0.6;
var I=JSON.parse(require('fs').readFileSync(0,'utf8'));var D={fas:I.fas,rules:I.rules};
var mine=I.mine,get=I.get.map(function(x){return x.id;}),myAfter=mine.filter(function(x){return I.give.indexOf(x.id)<0;}).concat(I.get);
var b1=lineupWithFA(mine,1),kA=1+Math.max(0,I.give.length-get.length),a1=lineupWithFA(myAfter,kA);
var h=tlRead({name:'X'},I.give,get,mine,I.get,b1,a1,myAfter,kA,I.c1,I.c2,0.5,'pts/week');
process.stdout.write(h.match(/rr-v">([^<]*)/)[1]);"""
    r = subprocess.run(["node", "-e", js], capture_output=True, text=True, check=True,
                       input=json.dumps({"fas": FAS, "rules": RULES, "mine": mine, "give": give, "get": get_ps,
                                         "c1": c1, "c2": c2}))
    return r.stdout


@pytest.mark.skipif(not shutil.which("node"), reason="node isn't installed")
def test_free_agent_pickups_count_below_projection():
    js = _js(FNS + ["faReal"], ["BAD", "VMODE", "BC", "BENCH_FIT", "RET_SLIP", "RET_GUESS", "FA_REAL"]) + """
var I=JSON.parse(require('fs').readFileSync(0,'utf8'));var D={fas:I.fas,rules:I.rules};
var full=I.r,short=full.slice(0,10).concat(full.slice(13));BC={};var a=lineupWithFA(full,1);BC={};var b=lineupWithFA(short,4);
FA_REAL=1;BC={};var c=lineupWithFA(short,4);process.stdout.write(JSON.stringify([a,b,c]));"""
    r = subprocess.run(["node", "-e", js], capture_output=True, text=True, check=True,
                       input=json.dumps({"fas": FAS, "rules": RULES, "r": roster()}))
    full, real, old = json.loads(r.stdout)
    assert real < old < full          # three forwards gone: refilled from free agents, now at 80% of projection


@pytest.mark.skipif(not shutil.which("node"), reason="node isn't installed")
def test_read_never_says_take_it_on_close_or_uneven_or_goalie_hole():
    mine = roster()
    star = p(99, "F", 2.9)
    one = [0]
    five = [0, 1, 2, 100, 200]          # three forwards, a defenseman and a goalie
    assert verdict(mine, one, [star], 0.8, 1) != "I’d take it"          # close call
    assert verdict(mine, one, [star], 1.5, 1) == "I’d take it"          # clear 1-for-1
    assert verdict(mine, five, [star], 1.5, 6).startswith("Not enough for 5-for-1")
    assert verdict(mine, five, [star], 3.0, 6) == "Only if you’ll add a goalie"
    assert verdict(mine, [0, 1, 2, 100, 101], [star], 3.0, 6) == "I’d take it"
