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


if __name__ == "__main__":
    unittest.main()
