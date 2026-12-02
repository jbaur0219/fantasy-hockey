"""Daily self-check (roadmap #6): the compare logic, with a fake read-only ESPN built from the app's own data and then
made-up differences. Uses the replayed Nov 20 snapshot's site data when tools/qa/page.py has made it (/tmp/fhqa/data.json),
else a small hand-built site."""
import copy, json, os, sys, unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import analyze as A  # noqa: E402
import selfcheck as SC  # noqa: E402

SNAP = Path("/tmp/fhqa/data.json")
SLOT_ID = {v: k for k, v in A.SLOT_NAMES.items()}
SLOT_ID["IR"] = 13          # any id ESPN uses that is not a lineup spot reads as IR (analyze.slot_name)
CFG = {"season": 2027, "league": "1", "team": 1, "cookies": {}}


def small_site():
    mine = [{"id": 10 + i, "n": f"Player {i}", "slot": "F" if i < 3 else "BN"} for i in range(5)]
    return {"teams": [{"id": 1, "me": True}, {"id": 2}], "mine": mine, "fas": [{"id": 99, "n": "Free Agent"}],
            "pending": [], "gameplan": {"moves_left": 4, "limit": 6, "moves_used": 2, "unlimited": False},
            "clock": {"built": 1},
            "sb": {"mp": 8, "sp0": 43, "today": 4, "dates": ["d"] * 7, "done": False,
                   "fl": {str(d): {str(p["id"]): p["slot"] for p in mine} for d in range(4, 7)},
                   "games": [{"a": 1, "b": 2, "as": 77.5, "bs": 55.3}],
                   "pw": {"10": 12.4, "11": 3.0, "12": 0.0, "13": 5.5}}}


def site():
    if SNAP.exists():
        s = json.loads(SNAP.read_text().replace("<\\/", "</"))
        sb = s["sb"]
        me = next(t["id"] for t in s["teams"] if t.get("me"))
        sb["fl"] = {str(d): {str(p["id"]): p["slot"] for p in s["mine"]} for d in range(sb["today"], len(sb["dates"]))}
        s["gameplan"]["moves_used"] = s["gameplan"]["limit"] - s["gameplan"]["moves_left"]
        CFG["team"] = me
        return s
    return small_site()


class FakeESPN:
    """Answers the self-check's GETs from a 'truth' (what ESPN holds). Records every request so we can prove it only reads."""

    def __init__(self, site):
        app = SC.app_view(site)
        self.me = app["me"]
        self.roster = set(app["roster"])
        self.days = {d: dict(v) for d, v in app["days"].items() if v}
        self.used = site["gameplan"]["moves_used"]
        self.score = list(app["score"])
        self.pts = dict(app["pts"])
        self.mp, self.sp0 = app["mp"], app["sp0"]
        self.pending = []
        self.calls = []

    def entries(self, slots):
        return [{"playerId": p, "lineupSlotId": SLOT_ID.get(s, 0)} for p, s in slots.items()]

    def __call__(self, url, cookies, params=None, headers=None):
        self.calls.append(params)
        p = dict(params)
        views = [v for k, v in params if k == "view"]
        if "mRoster" in views:
            if "scoringPeriodId" in p:
                slots = self.days.get(p["scoringPeriodId"] - self.sp0, {})
            else:
                slots = {pid: "BN" for pid in self.roster}
            return {"teams": [{"id": self.me, "roster": {"entries": self.entries(slots)}}]}
        if "mMatchupScore" in views:
            return {"status": {"currentMatchupPeriod": self.mp},
                    "teams": [{"id": self.me, "transactionCounter": {"matchupAcquisitionTotals": {str(self.mp): self.used}}}],
                    "schedule": [{"matchupPeriodId": self.mp,
                                  "home": {"teamId": self.me, "totalPoints": self.score[0], "rosterForMatchupPeriod": {"entries": [
                                      {"playerId": k, "playerPoolEntry": {"appliedStatTotal": v}} for k, v in self.pts.items()]}},
                                  "away": {"teamId": 999, "totalPoints": self.score[1]}}]}
        raise AssertionError(f"unexpected request {params}")

    def fetch_pending(self, cfg):
        return {"transactions": [{"id": f"t{i}", "status": "PENDING", "type": "WAIVER", "teamId": self.me,
                                  "items": [{"type": "ADD", "playerId": a, "toTeamId": self.me},
                                            {"type": "DROP", "playerId": d, "fromTeamId": self.me}]}
                                 for i, (a, d) in enumerate(self.pending)]}


def check(s, fake):
    return SC.run(s, CFG, fetch=fake, fetch_pending=fake.fetch_pending)


class SelfCheck(unittest.TestCase):
    def setUp(self):
        self.site = site()
        self.fake = FakeESPN(self.site)

    def test_everything_matches(self):
        res = check(self.site, self.fake)
        self.assertEqual(res["diffs"], [])
        self.assertTrue(res["ok"])
        self.assertEqual(res["skipped"], [])
        self.assertIsNone(SC.push_text(res["diffs"]))
        for params in self.fake.calls:                       # read-only: only the read views, never a write
            self.assertTrue(all(k in ("view", "forTeamId", "scoringPeriodId") for k, _ in params))

    def test_dropped_player_still_in_app_is_important(self):
        gone = sorted(self.fake.roster)[0]
        self.fake.roster.discard(gone)
        res = check(self.site, self.fake)
        imp = [d for d in res["diffs"] if d["important"]]
        self.assertEqual([d["part"] for d in imp], ["roster"])
        self.assertIn("the app still has", imp[0]["what"])
        self.assertTrue(SC.push_text(res["diffs"]).startswith("App and ESPN disagree: the app still has "))

    def test_wrong_moves_left(self):
        self.fake.used += 1
        res = check(self.site, self.fake)
        self.assertEqual([d["part"] for d in res["diffs"]], ["moves"])
        self.assertTrue(res["diffs"][0]["important"])

    def test_pending_claim_uses_a_move(self):
        add = 987654321
        drop = sorted(self.fake.roster)[0]
        self.fake.pending = [(add, drop)]
        res = check(self.site, self.fake)
        parts = sorted(d["part"] for d in res["diffs"])
        self.assertEqual(parts, ["claims", "moves"])         # app knows neither the claim nor the move it uses
        self.site["pending"] = [{"add": add, "drop": drop, "this_week": True}]
        self.site["gameplan"]["moves_left"] -= 1
        res = check(self.site, self.fake)
        self.assertEqual(res["diffs"], [])

    def test_points_mismatch_is_important(self):
        pid = next(iter(self.fake.pts))
        self.fake.pts[pid] = round(self.fake.pts[pid] + 3.1, 1)
        res = check(self.site, self.fake)
        self.assertEqual([d["part"] for d in res["diffs"]], ["points"])
        self.assertTrue(res["diffs"][0]["important"])
        self.fake.pts[pid] -= 3.08                             # rounding noise is not a difference
        self.fake.pts[pid] = round(self.fake.pts[pid], 2)
        self.assertEqual(check(self.site, self.fake)["diffs"], [])

    def test_lineup_and_score_are_logged_not_pushed(self):
        d = min(self.fake.days)
        pid = next(iter(self.fake.days[d]))
        self.fake.days[d][pid] = "BN" if self.fake.days[d][pid] != "BN" else "F"
        self.fake.score[0] += 4
        res = check(self.site, self.fake)
        self.assertEqual(sorted(x["part"] for x in res["diffs"]), ["lineup", "score"])
        self.assertFalse(any(x["important"] for x in res["diffs"]))
        self.assertIsNone(SC.push_text(res["diffs"]))

    def test_unreadable_espn_is_not_a_difference(self):
        def broken(url, cookies, params=None, headers=None):
            raise SystemExit("ESPN rejected your login cookies")
        res = SC.run(self.site, CFG, fetch=broken, fetch_pending=lambda c: None)
        self.assertEqual(res["diffs"], [])
        self.assertIn("roster", res["skipped"])
        self.assertIn("moves left", res["skipped"])
        self.assertTrue(res["errors"])

    def test_one_push_a_day(self):
        self.fake.used += 1
        res = check(self.site, self.fake)
        runs, txt = SC.record([], res, "2026-12-02")
        self.assertTrue(txt)
        res2 = check(self.site, self.fake)
        runs, txt2 = SC.record(runs, res2, "2026-12-02")
        self.assertIsNone(txt2)                               # same day: logged, not pushed again
        runs, txt3 = SC.record(runs, check(self.site, self.fake), "2026-12-03")
        self.assertTrue(txt3)
        ok = check(self.site, FakeESPN(self.site))
        runs, txt4 = SC.record(runs, ok, "2026-12-04")
        self.assertIsNone(txt4)                               # everything matches: no push
        self.assertIn("everything matches", SC.report(runs))
        self.assertLessEqual(len(runs), SC.KEEP_RUNS)


if __name__ == "__main__":
    unittest.main()
