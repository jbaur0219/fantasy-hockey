"""Trade finder Sell high / Buy low tags (app.js luckOf / luckTag, run through node) and the line-promotion push for
free agents (build.promo_state + server.promo_alert)."""
import importlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest import mock

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import build as B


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


def tags(players):
    js = _js(["f", "luckOf", "luckTag"], ["LUCK_GP"]) + """
var P=JSON.parse(require('fs').readFileSync(0,'utf8'));
process.stdout.write(JSON.stringify(P.map(function(x){return [luckTag(x[0],true),luckTag(x[0],false)];})));"""
    r = subprocess.run(["node", "-e", js], input=json.dumps([[p] for p in players]), capture_output=True, text=True,
                       check=True)
    return json.loads(r.stdout)


def sk(**k):
    return {"id": 1, "n": "A B", "grp": "F", "gp": 25, "g": 12, "sog": 70, "shp": 12 / 70, "ixg": 7.0, "gx": 5.0, **k}


@pytest.mark.skipif(not shutil.which("node"), reason="node isn't installed")
def test_tags_depend_on_luck_and_whose_player():
    hot, cold, even, few, goalie, linemates = tags([
        sk(), sk(g=4, ixg=8.5, gx=-4.5, shp=4 / 70), sk(gx=1.0), sk(gp=8), {**sk(), "grp": "G"},
        sk(gx=0.5, ogx=7.0)])
    assert hot[0]["w"] == "Sell high" and hot[0]["good"] and hot[1]["w"] == "Running hot" and not hot[1]["good"]
    assert "12 goals on 7.0 expected (17% shooting)" in hot[0]["why"] and hot[0]["why"].endswith("cool off.")
    assert cold[1]["w"] == "Buy low" and cold[1]["good"] and cold[0]["w"] == "Don’t sell low"
    assert cold[1]["why"].endswith("pick up.")
    assert even == [None, None] and few == [None, None] and goalie == [None, None]
    assert linemates[0]["w"] == "Sell high" and "linemates 7 goals above expected" in linemates[0]["why"]


def fa(pid, ev, ppu, out, grp="F", **k):
    return {"id": pid, "n": f"P{pid}", "tm": "BUF", "pos": "C" if grp == "F" else "D", "grp": grp, "rl": "x",
            "ev": ev, "ppu": ppu, "out": out, "own": 12.0, "g7": 3, "inj": "ACTIVE", **k}


def test_promo_state_marks_top_roles_and_good_players():
    site = {"fas": [fa(1, "F2", 0, 2.0), fa(2, "F3", 0, 1.0), fa(3, "D2", 1, 1.5, grp="D"), fa(4, "F1", 1, 2.5, inj="OUT"),
                    fa(5, "F1", 0, 2.2, rl="Not listed")],
            "gameplan": {"moves": [{"add": {"id": 3}}]}}
    with mock.patch.object(B.R, "health", return_value={"state": "live"}):
        st = B.promo_state(site)["fa"]
    assert set(st) == {"1", "2", "3"}                      # injured and unlisted players are left out
    assert st["1"]["top"] and not st["2"]["top"] and st["3"]["top"]   # top six / PP1
    assert st["3"]["plan"] and st["1"]["role"] == "second line"
    with mock.patch.object(B.R, "health", return_value={"state": "missing"}):
        assert B.promo_state(site) is None


class PromoAlertTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        os.environ["DATA_DIR"] = str(self.tmp)
        import server
        self.S = importlib.reload(server)
        self.sent = []
        self.p1 = mock.patch.object(self.S, "alert", lambda t, b, tag="x", team=None: self.sent.append((t, b, tag)))
        self.p1.start()
        self.day = datetime(2026, 12, 11, 12, 0)
        self.p2 = mock.patch.object(self.S, "et_now", lambda: self.day)
        self.p2.start()

    def tearDown(self):
        self.p1.stop()
        self.p2.stop()
        shutil.rmtree(self.tmp, ignore_errors=True)

    @staticmethod
    def st(top, role, ok=True, plan=False, out=2.0, n="Jiri Kulich"):
        return {"fa": {"7": {"n": n, "tm": "BUF", "pos": "C", "top": top, "role": role, "out": out, "ok": ok,
                             "own": 12.4, "g7": 3, "plan": plan}}}

    def test_one_push_on_a_real_promotion_and_none_after(self):
        seen = {}
        self.S.promo_alert(self.st(False, "third line"), seen)          # first look: only records roles
        self.assertEqual(self.sent, [])
        self.S.promo_alert(self.st(True, "second line and first power-play unit"), seen)
        self.assertEqual(len(self.sent), 1)
        t, b, tag = self.sent[0]
        self.assertEqual(t, "Jiri Kulich moves up")
        self.assertEqual(b, "Jiri Kulich (BUF, C) is now on the second line and first power-play unit, up from the third "
                            "line. He's a free agent in your league, rostered in 12% of leagues, 3 games in the next 7 "
                            "days. Worth a look?")
        self.assertNotIn(" add ", b.lower())                          # discovery, not an order
        self.S.promo_alert(self.st(False, "third line"), seen)          # back down, then up again within 3 weeks
        self.S.promo_alert(self.st(True, "second line"), seen)
        self.assertEqual(len(self.sent), 1)

    def test_says_only_what_changed(self):
        """User, 2026-12-18: "is now on the top pair and first power-play unit, up from the top pair and second
        power-play unit" read like nothing moved. Name the step up and what stayed."""
        def st(top, tier, pp, role):
            return {"fa": {"7": {"n": "Sam Rinzel", "tm": "CHI", "pos": "D", "top": top, "role": role, "tier": tier,
                                 "pp": pp, "out": 2.0, "ok": True, "own": 21.0, "g7": 3, "plan": False}}}
        seen = {}
        self.S.promo_alert(st(False, "top pair", 2, "top pair and second power-play unit"), seen)
        self.S.promo_alert(st(True, "top pair", 1, "top pair and first power-play unit"), seen)
        self.assertTrue(self.sent[0][1].startswith("Sam Rinzel (CHI, D) moves up from the second to the first "
                                                   "power-play unit and stays on the top pair. He's a free agent"))
        mv = self.S.promo_move
        x = {"role": "second line and first power-play unit", "tier": "second line", "pp": 1}
        self.assertEqual(mv([False, "third line", "third line", 0], x),
                         "moves up from the third line to the second line and first power-play unit")
        self.assertEqual(mv([False, "third line and first power-play unit", "third line", 1], x),
                         "moves up from the third line to the second line and stays on the first power-play unit")

    def test_waits_for_the_daily_update(self):
        seen = {}
        self.S.promo_alert(self.st(False, "third line"), seen)
        self.S.promo_alert(self.st(True, "second line"), seen, quiet=True)   # 9:20, update due at 11
        self.assertEqual(self.sent, [])
        self.S.promo_alert(self.st(True, "second line"), seen)               # after it
        self.assertEqual(len(self.sent), 1)

    def test_no_push_for_weak_planned_switched_off_or_at_night(self):
        for kw in ({"ok": False}, {"plan": True}):
            seen = {}
            self.S.promo_alert(self.st(False, "third line"), seen)
            self.S.promo_alert(self.st(True, "second line", **kw), seen)
        self.assertEqual(self.sent, [])
        (self.S.tdir(None)).mkdir(parents=True, exist_ok=True)
        (self.S.tdir(None) / self.S.ALERT_PREFS).write_text(json.dumps({"promo": False}))
        seen = {}
        self.S.promo_alert(self.st(False, "third line"), seen)
        self.S.promo_alert(self.st(True, "second line"), seen)
        self.assertEqual(self.sent, [])
        self.assertTrue(seen["roles"]["7"][0])                           # still tracked while off
        (self.S.tdir(None) / self.S.ALERT_PREFS).write_text(json.dumps({"promo": True}))
        seen = {}
        self.S.promo_alert(self.st(False, "third line"), seen)
        self.day = datetime(2026, 12, 11, 23, 30)
        self.S.promo_alert(self.st(True, "second line"), seen)
        self.assertEqual(self.sent, [])
        self.day = datetime(2026, 12, 12, 9, 5)                          # sent in the morning instead
        self.S.promo_alert(self.st(True, "second line"), seen)
        self.assertEqual(len(self.sent), 1)
