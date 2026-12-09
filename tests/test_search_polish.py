"""The move search's polish step (core.Model.polish, 2026-12-09): never worse than the hill-climb it starts from,
repeatable build to build, and it keeps the previous plan's head start."""
import random
import unittest
from unittest import mock

import core as C
import longterm as LT
from test_plan_list import fake_inputs, player

DAYS = [f"D{i}" for i in range(7)]


def week(seed):
    rnd = random.Random(seed)
    ro = [(player(100 + i, f"F{i}", out=2.0), [rnd.choice([0, 2.0, 2.2]) for _ in DAYS], None) for i in range(8)]
    ro += [(player(150 + i, f"Weak{i}", out=1.0), [rnd.choice([0, 0, 1.0]) for _ in DAYS], 1.0) for i in range(4)]
    ro += [(player(300 + i, f"D{i}", grp="D", out=1.8), [rnd.choice([0, 1.8]) for _ in DAYS], None) for i in range(5)]
    fas = [(player(1 + k, f"Stream{k}"), [rnd.choice([0, 0, 1.4, 1.8]) for _ in DAYS]) for k in range(20)]
    return fake_inputs(ro, fas)


class Polish(unittest.TestCase):
    def model(self, seed):
        ents = week(seed)
        return C.Model(ents[1], ents[2], len(DAYS), {})

    def test_never_worse_and_repeatable(self):
        for seed in range(12):
            M = self.model(seed)
            start = M.search(M.greedy(7), 7)
            a = M.polish(start, 7)
            self.assertGreaterEqual(M.score(a), M.score(start) - 1e-9)
            self.assertEqual(a, self.model(seed).polish(start, 7))

    def test_previous_plan_keeps_its_head_start(self):
        M = self.model(3)
        start = M.search(M.greedy(7), 7)
        keep = set(start)
        out = M.polish(start, 7, keep)
        adj = lambda ms: M.score(ms) + C.STICKY * sum(1 for m in ms if m in keep)   # noqa: E731
        self.assertGreaterEqual(adj(out), adj(start) - 1e-9)

    def test_plan_still_works_end_to_end(self):
        ents = week(5)
        with mock.patch.object(C, "build_inputs", return_value=ents), \
                mock.patch.object(C, "cost", return_value=0.0), \
                mock.patch.object(LT, "assess", return_value=None):
            res = C.plan([], [], None, len(DAYS), DAYS, {}, {}, 7, {}, reasons=False)
        self.assertLessEqual(len(res["moves"]), 7)
        self.assertGreater(res["gain"], 0)


if __name__ == "__main__":
    unittest.main()
