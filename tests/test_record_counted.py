"""Track record: a made move is scored on your team's real days (2026-12-01, Timmins for Drysdale showed -0.7).
The plan listed it Monday; it was made after Monday's lock, so ESPN made the change Tuesday. Drysdale scored 0.7 for
you Monday and nothing after; Timmins played Tuesday (1.5 in your lineup). The move gained 1.5, not -0.7."""
import sys, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import record as RC  # noqa: E402

TIM, DRY = 111, 222
LABELS = ["Mon Nov 30", "Tue Dec 1", "Wed Dec 2", "Thu Dec 3", "Fri Dec 4", "Sat Dec 5", "Sun Dec 6"]


def entry(result="done", day="Mon Nov 30"):
    return {"mp": 10, "day": day, "result": result, "add": {"id": TIM}, "drop": {"id": DRY},
            "base": {"a": [20.0, 20], "d": [30.0, 22], "at": 1}}


def sb(today=1, dp=None, pt=None):
    return {"mp": 10, "labels": LABELS, "today": today, "dp": dp if dp is not None else {"0": {"1": [[DRY, "D", 0.7, "J. Drysdale", "D", "PHI"]]}},
            "pt": pt if pt is not None else {str(TIM): 1.5}}


class Counted(unittest.TestCase):
    def setUp(self):
        # season totals now: Timmins played Mon (0.8 for his NHL team, before he was yours) and Tue (1.5); Drysdale Mon 0.7
        RC.STATE["tot"] = {TIM: [22.3, 22], DRY: [30.7, 23]}

    def test_old_pair_score_was_negative(self):
        self.assertEqual(RC._score(entry())["actual"], 1.6)   # 2.3 - 0.7: counts Timmins' Monday game before he was yours
        RC.STATE["tot"][TIM] = [20.0, 21]                      # and with a scoreless Tuesday it goes negative
        self.assertEqual(RC._score(entry())["actual"], -0.7)

    def test_made_move_counts_only_your_team(self):
        sc = RC.counted_score(entry(), sb(), 1, {str(TIM): "D"})
        self.assertEqual(sc["actual"], 1.5)                     # Timmins' Tuesday for you; Drysdale's Monday isn't a cost
        RC.STATE["tot"][TIM] = [20.8, 21]
        sc = RC.counted_score(entry(), sb(pt={str(TIM): 0}), 1, {str(TIM): "D"})
        self.assertEqual(sc["actual"], 0.0)                     # a quiet first game is zero, never negative
        self.assertEqual(sc["pair"], 0.1)

    def test_bench_games_and_later_points_of_the_drop(self):
        RC.STATE["tot"][DRY] = [32.7, 24]                       # Drysdale scored 2.0 for his new team on Wednesday
        s = sb(today=3, dp={"0": {"1": [[DRY, "D", 0.7, "", "", ""]]}, "1": {"1": [[TIM, "BN", 1.5, "", "", ""]]},
                            "2": {"1": [[TIM, "D", 1.0, "", "", ""]]}}, pt={})
        sc = RC.counted_score(entry(), s, 1, {str(TIM): "D"})
        self.assertEqual(sc["actual"], -1.0)                    # 1.0 counted (his bench 1.5 didn't) minus Drysdale's 2.0

    def test_skipped_and_unreadable_keep_the_old_score(self):
        self.assertIsNone(RC.counted_score(entry("missed"), sb(), 1, {}))
        self.assertIsNone(RC.counted_score(entry(), sb(today=2, dp={"0": {}}), 1, {}))   # day 2 not read
        e = entry(); e["mp"] = 9
        self.assertIsNone(RC.counted_score(e, sb(), 1, {}))


if __name__ == "__main__":
    unittest.main()
