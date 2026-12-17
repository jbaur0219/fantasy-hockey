"""NHL.com's stats API only answers queries shaped like its own site's (since 2026-12-17; anything else is 400)."""
import unittest

import requests

import enrich as E


class NhlQuery(unittest.TestCase):
    def test_query_matches_nhl_com_shape(self):
        url = requests.Request("GET", "https://api.nhle.com/stats/rest/en/skater/summary",
                               params=E.nhl_params(20262027, 100)).prepare().url
        q = url.split("?", 1)[1]
        self.assertTrue(q.startswith("isAggregate=false&isGame=false&sort="))
        self.assertIn("&start=100&limit=100&", q)
        self.assertTrue(q.endswith("cayenneExp=gameTypeId%3D2+and+seasonId%3C%3D20262027+and+seasonId%3E%3D20262027"))


if __name__ == "__main__":
    unittest.main()
