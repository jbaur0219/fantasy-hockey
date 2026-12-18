"""Playoffs planner (playoffs.py, roadmap #7, 2026-12-02): playoff weeks from the league's own settings, each NHL team's
games in them, and who to trade for / shop / hold. Shown in the app only from Feb 1 to the trade deadline."""
import sys
import unittest
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import playoffs as PO          # noqa: E402

ET = ZoneInfo("America/New_York")
SP_NOW = 63                    # Mon Nov 30, 2026 (matchup 10)
ABBR = {1: "WSH", 2: "DAL", 3: "NJ", 4: "TOR", 5: "BOS"}


def ms(y, m, d, h=19):
    return int(datetime(y, m, d, h, tzinfo=ET).timestamp() * 1000)


def league(reg=24, total=27, spots=7, seed=4, periods=None, deadline=None, cur=10):
    mps = periods or {str(i): [i] for i in range(1, total + 1)}
    return {"status": {"currentMatchupPeriod": cur},
            "settings": {"scheduleSettings": {"matchupPeriodCount": reg, "matchupPeriods": mps, "playoffTeamCount": spots},
                         "tradeSettings": {"deadlineDate": deadline if deadline is not None else ms(2027, 2, 26, 7)}},
            "schedule": [{"matchupPeriodId": cur, "home": {"teamId": 1, "pointsByScoringPeriod": {str(SP_NOW): 10.0}},
                          "away": {"teamId": 2, "pointsByScoringPeriod": {str(SP_NOW): 8.0}}}],
            "teams": [{"id": 1, "playoffSeed": seed}] + [{"id": i, "playoffSeed": i} for i in range(2, 13)]}


def games(per_team):
    """per_team: {abbrev: [games in playoff week 1, 2, 3]}; games spread over each week from sp 168. Plus one game on
    sp 63 (Nov 30, 7 PM Eastern) that anchors the dates."""
    tid = {v: k for k, v in ABBR.items()}
    out = {k: {} for k in ABBR}
    out[1][str(SP_NOW)] = [{"date": ms(2026, 11, 30)}]
    for ab, wk in per_team.items():
        for w, n in enumerate(wk):
            for j in range(n):
                sp = 168 + 7 * w + j
                out[tid[ab]].setdefault(str(sp), []).append({"date": 1})
    return out


def pl(i, grp, tm, out, inj="ACTIVE", slot="F", sp=None, **kw):
    p = {"id": i, "n": f"P{i}", "pos": {"F": "C", "D": "D", "G": "G"}[grp], "grp": grp, "tm": tm, "out": out,
         "inj": inj, "slot": slot}
    if sp is not None:
        p["sp"] = sp
    p.update(kw)
    return p


# average team: (4+4+4 + 3+3+3 + 2+3+4 + 3+3+3 + 3+3+3) / 5 = 9.6 playoff games
SCHED = {"WSH": [4, 4, 4], "DAL": [3, 3, 3], "NJ": [2, 3, 4], "TOR": [3, 3, 3], "BOS": [3, 3, 3]}


def site(mine, others, block=()):
    return {"teams": [{"id": 1, "me": True, "players": mine},
                      {"id": 2, "me": False, "players": others, "block": list(block)}]}


class Weeks(unittest.TestCase):
    def test_playoff_weeks_come_from_the_league_settings(self):
        w = PO.playoff_weeks(league())
        self.assertEqual([x["mp"] for x in w], [25, 26, 27])
        self.assertEqual(w[0]["sp0"], SP_NOW + 15 * 7)          # 168 = Mon Mar 15
        self.assertEqual([x["sp0"] for x in w], [168, 175, 182])

    def test_a_two_week_matchup_before_the_playoffs_shifts_them(self):
        mps = {str(i): [i] for i in range(1, 28)}
        mps["18"] = [18, 19]                                      # e.g. a matchup around the All-Star break
        w = PO.playoff_weeks(league(periods=mps))
        self.assertEqual(w[0]["sp0"], 175)

    def test_no_playoffs_means_nothing(self):
        self.assertIsNone(PO.playoff_weeks(league(reg=27, total=27)))
        self.assertIsNone(PO.build(league(reg=27, total=27), site([], []), games(SCHED), ABBR, ms(2026, 12, 2), 1))

    def test_unreadable_settings_mean_nothing(self):
        self.assertIsNone(PO.playoff_weeks({"settings": {}}))

    def test_rounds_and_byes(self):
        self.assertEqual(PO.rounds_and_byes(7), (3, 1))
        self.assertEqual(PO.rounds_and_byes(8), (3, 0))
        self.assertEqual(PO.rounds_and_byes(6), (3, 2))
        self.assertEqual(PO.rounds_and_byes(4), (2, 0))

    def test_dates_window_and_team_games(self):
        p = PO.build(league(), site([], []), games(SCHED), ABBR, ms(2026, 12, 2), 1, season=2027)
        self.assertEqual([(w["d0"], w["d1"]) for w in p["weeks"]],
                         [("2027-03-15", "2027-03-21"), ("2027-03-22", "2027-03-28"), ("2027-03-29", "2027-04-04")])
        self.assertEqual(p["from"], "2027-02-01")                 # the user's rule: nothing about the playoffs before Feb
        self.assertEqual(p["until"], "2027-02-26")                # the league's trade deadline
        self.assertEqual(p["teams"]["NJ"], [2, 3, 4])
        self.assertAlmostEqual(sum(p["avg"]), 9.6, places=1)
        self.assertEqual((p["spots"], p["rounds"], p["byes"], p["seed"]), (7, 3, 1, 4))
        self.assertEqual((p["seeds"]["1"], p["seeds"]["12"], len(p["seeds"])), (4, 12, 12))   # Standings' order and playoff line


class Lists(unittest.TestCase):
    def build(self, mine, others, block=()):
        return PO.build(league(), site(mine, others, block), games(SCHED), ABBR, ms(2026, 12, 2), 1, season=2027)

    def test_shop_hold_and_trade_for(self):
        mine = [pl(1, "F", "NJ", 2.0), pl(2, "F", "WSH", 2.0), pl(3, "F", "DAL", 2.0), pl(4, "F", "BOS", 1.0)]
        others = [pl(10, "F", "WSH", 2.2), pl(11, "F", "DAL", 2.5), pl(12, "F", "WSH", 0.8)]
        p = self.build(mine, others, block=[10])
        self.assertEqual([r["id"] for r in p["hold"]], [2])        # 12 games, 2.4 games above average
        self.assertEqual([r["id"] for r in p["buy"]], [10])        # 11 (DAL) is average; 12 can't start for you
        self.assertEqual(p["buy"][0]["block"], 1)
        self.assertEqual(p["buy"][0]["team"], 2)
        self.assertEqual(p["sell"], [])                            # 9 games vs 9.6: noise, not a reason to trade

    def test_light_schedule_is_shopped(self):
        sched = dict(SCHED, NJ=[2, 2, 3])                          # 7 games, average 8.8
        mine = [pl(1, "F", "NJ", 2.0), pl(2, "F", "TOR", 2.0), pl(3, "F", "BOS", 2.0)]
        p = PO.build(league(), site(mine, []), games(sched), ABBR, ms(2026, 12, 2), 1, season=2027)
        self.assertEqual([r["id"] for r in p["sell"]], [1])
        self.assertEqual(p["sell"][0]["g"], [2, 2, 3])
        self.assertLess(p["sell"][0]["edge"], -PO.EDGE)

    def test_injured_and_ir_players_are_left_out(self):
        mine = [pl(1, "F", "WSH", 2.0, inj="OUT"), pl(2, "F", "WSH", 2.0, slot="IR"), pl(3, "F", "WSH", 2.0, ret="season"),
                pl(4, "F", "DAL", 2.0)]
        others = [pl(10, "F", "WSH", 2.5, inj="INJURY_RESERVE")]
        p = self.build(mine, others)
        self.assertEqual(p["hold"], [])
        self.assertEqual(p["buy"], [])

    def test_goalies_count_their_start_chance(self):
        mine = [pl(1, "G", "DAL", 2.0, sp=0.8), pl(2, "G", "BOS", 2.0, sp=0.8)]
        others = [pl(10, "G", "WSH", 3.0, sp=0.7), pl(11, "G", "WSH", 3.0, sp=0.2)]
        p = self.build(mine, others)
        self.assertEqual([r["id"] for r in p["buy"]], [10])        # a backup (0.6 a team game) can't start for you
        self.assertAlmostEqual(p["buy"][0]["pg"], 2.1, places=2)



class Window(unittest.TestCase):
    """From Feb 1 until the playoffs start, the long-term cost of a drop also counts the playoff weeks."""

    def tearDown(self):
        import longterm as LT
        LT.set_playoffs([])

    def test_window_is_february_to_the_first_playoff_day(self):
        g = games(SCHED)
        self.assertEqual(PO.window_days(league(), g, ms(2027, 1, 31, 23), 2027, 150), [])       # still January
        d = PO.window_days(league(), g, ms(2027, 2, 1, 1), 2027, 155)
        self.assertEqual((d[0], d[-1], len(d)), (168, 188, 21))
        self.assertEqual(PO.window_days(league(), g, ms(2027, 3, 15), 2027, 168), [])          # playoffs started
        self.assertEqual(PO.window_days(league(reg=27), g, ms(2027, 2, 5), 2027, 155), [])     # no playoffs

    def test_future_games_add_the_playoff_weeks_once(self):
        import longterm as LT
        g, ab = games(SCHED), ABBR
        self.assertEqual(LT.future_games(g, ab, 160)["WSH"], 8)        # days 160-180 hold two playoff weeks (4 + 4)
        LT.set_playoffs(range(168, 189))
        self.assertEqual(LT.future_games(g, ab, 160)["WSH"], 12)       # all 12, the overlap counted once
        self.assertEqual(LT.future_games(g, ab, 160)["NJ"], 9)
        self.assertEqual(LT.span(), "the next 3 weeks and your playoffs")

    def test_drop_cost_rises_for_a_big_playoff_schedule(self):
        import longterm as LT
        g = games(SCHED)
        y, x = pl(1, "F", "WSH", 2.0, own=90), pl(2, "F", "NJ", 1.6, own=5)
        before = LT.cost(y, x, LT.future_games(g, ABBR, 140))
        LT.set_playoffs(range(168, 189))
        after = LT.cost(y, x, LT.future_games(g, ABBR, 140))
        self.assertEqual(before, 0.0)                                  # 3 weeks in January-style: no games counted here
        self.assertGreater(after, 2.0)                                 # 12 playoff games vs 9: a real cost
        self.assertIn("and your playoffs", " ".join(LT.assess(y, x, LT.future_games(g, ABBR, 140))["lines"]))


class Pushes(unittest.TestCase):
    def data(self):
        mine = [pl(1, "F", "NJ", 2.0), pl(2, "F", "TOR", 2.0)]
        sched = dict(SCHED, NJ=[2, 2, 3])
        p = PO.build(league(), site(mine, [pl(10, "F", "WSH", 2.2)], block=[10]), games(sched), ABBR,
                     ms(2027, 2, 5), 1, season=2027)
        return {"playoffs": p}

    def test_open_eve_and_quiet(self):
        import build as B
        sd = self.data()
        self.assertIsNone(B.playoff_alert(sd, ms(2026, 12, 2, 12)))           # December: nothing
        a = B.playoff_alert(sd, ms(2027, 2, 1, 11))
        self.assertEqual(a["key"], "open-2027-02-01")
        self.assertIn("Weeks 25-27 (Mar 15 to Apr 4)", a["body"])
        self.assertIn("Best target: P10 (WSH, 12 games", a["body"])
        self.assertIn("on the block", a["body"])
        self.assertIn("Shop P1 (NJ plays 7)", a["body"])
        e = B.playoff_alert(sd, ms(2027, 2, 25, 11))
        self.assertEqual(e["key"], "eve-2027-02-26")
        self.assertIn("Trades close tomorrow at 7:00 AM", e["body"])
        self.assertIsNone(B.playoff_alert(sd, ms(2027, 2, 26, 8)))            # deadline passed

    def test_server_sends_each_once_after_10am(self):
        import importlib, json, os, shutil, tempfile
        from unittest import mock
        tmp = Path(tempfile.mkdtemp())
        os.environ["DATA_DIR"] = str(tmp)
        try:
            import server
            S = importlib.reload(server)
            S.SEND_ALERTS = True
            work = S.DATA / "work"
            work.mkdir()
            sent = []
            po = {"key": "open-2027-02-01", "title": "t", "body": "b"}
            (work / "alerts_state.json").write_text(json.dumps({"lineup": None, "swing": None, "lookahead": None,
                                                                "playoffs": po}))
            from datetime import datetime as _dt
            from zoneinfo import ZoneInfo
            T = lambda h: _dt(2027, 2, 1, h, 0, tzinfo=ZoneInfo("America/New_York"))
            with mock.patch.object(S, "alert", lambda t, b, tag="x", team=None: sent.append(tag)), \
                    mock.patch.object(S, "et_now") as now:
                now.return_value = T(7)
                S.extra_alerts_for(work)
                self.assertEqual(sent, [])
                now.return_value = T(11)
                S.extra_alerts_for(work)
                S.extra_alerts_for(work)
            self.assertEqual(sent, ["fh-playoffs"])
        finally:
            os.environ.pop("DATA_DIR", None)
            shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
