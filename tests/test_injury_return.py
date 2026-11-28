"""Expected return dates for injured players (2026-11-28). ESPN's player object carries
injuryDetails {"expectedReturnDate": [y, m, d], "outForSeason": bool, "type": str}; the shapes below are copied from the
Nov 20 snapshot (Nathan MacKinnon OUT, back Dec 12; one IR player out for the season)."""
import unittest
from datetime import datetime
from zoneinfo import ZoneInfo

import analyze as A
import build


def ms(y, m, d, h=12):
    return int(datetime(y, m, d, h, tzinfo=ZoneInfo("America/New_York")).timestamp() * 1000)


class InjuryReturn(unittest.TestCase):
    def test_reads_espn_date(self):
        pl = {"injuryStatus": "OUT", "injuryDetails": {"expectedReturnDate": [2026, 12, 12], "outForSeason": False,
                                                        "type": "Lower Body"}}
        self.assertEqual(A.injury_return(pl), "2026-12-12")

    def test_out_for_season(self):
        pl = {"injuryStatus": "INJURY_RESERVE", "injuryDetails": {"expectedReturnDate": [2026, 12, 1], "outForSeason": True}}
        self.assertEqual(A.injury_return(pl), "season")

    def test_healthy_or_missing(self):
        self.assertIsNone(A.injury_return({"injuryStatus": "ACTIVE", "injuryDetails": {"expectedReturnDate": [2026, 1, 1]}}))
        self.assertIsNone(A.injury_return({"injuryStatus": "OUT"}))
        self.assertIsNone(A.injury_return({"injuryStatus": "OUT", "injuryDetails": {"expectedReturnDate": None}}))

    def test_attach_from_playercard(self):
        raw = [{"id": 1, "injuryStatus": "OUT", "injuryDetails": {"expectedReturnDate": [2026, 12, 12], "type": "Lower Body"}},
               {"id": 2, "injuryStatus": "ACTIVE"}]
        mac = {"id": 1, "inj": "OUT"}
        sd = {"mine": [mac], "fas": [{"id": 2, "inj": "ACTIVE"}], "teams": [{"players": [mac]}]}
        self.assertEqual(A.attach_returns(sd, raw), 1)
        self.assertEqual((mac["ret"], mac["ity"]), ("2026-12-12", "Lower Body"))
        self.assertNotIn("ret", sd["fas"][0])

    def test_push_phrase(self):
        now = ms(2026, 11, 28)                      # a Saturday
        self.assertEqual(build.return_phrase("2026-11-29", now), "expected back tomorrow")
        self.assertEqual(build.return_phrase("2026-12-02", now), "expected back Wednesday")
        self.assertEqual(build.return_phrase("2026-12-12", now), "expected back Dec 12")
        self.assertEqual(build.return_phrase("season", now), "out for the season")
        self.assertEqual(build.return_phrase("2026-11-20", now), "")     # stale date: say nothing
        self.assertEqual(build.return_phrase(None, now), "")

    def test_push_uses_it(self):
        sd = {"mine": [{"id": 1, "n": "Nathan MacKinnon", "inj": "OUT", "slot": "C", "ret": "2026-12-12"}],
              "gameplan": {"moves": []}}
        body = build.injury_alerts(sd, ms(2026, 11, 28))["1"]["body"]
        self.assertTrue(body.startswith("Nathan MacKinnon is out (expected back Dec 12)."), body)


if __name__ == "__main__":
    unittest.main()
