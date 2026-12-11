"""Operator alerts: /health for the outside uptime check (open even with sign-in on), the "updates are failing" push,
and Sentry reports that stay off without SENTRY_DSN and never flood the free plan."""
import http.client
import importlib
import json
import os
import shutil
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import monitor as MON


class MonitorTests(unittest.TestCase):
    def setUp(self):
        MON._SEEN.clear()
        MON._CLIENT.update(hour=0, n=0)

    def tearDown(self):
        MON._ON["sentry"] = False

    def test_off_without_dsn(self):
        with mock.patch.object(MON, "DSN", ""):
            self.assertFalse(MON.init())
        self.assertFalse(MON.message("boom"))
        self.assertFalse(MON.client_error({"msg": "x"}))
        with mock.patch.object(MON, "HEARTBEAT", ""):
            self.assertFalse(MON.heartbeat())

    def test_repeats_dropped_for_an_hour(self):
        self.assertTrue(MON._fresh("a", 1000))
        self.assertFalse(MON._fresh("a", 1000 + 3599))
        self.assertTrue(MON._fresh("a", 1000 + 3600))
        self.assertTrue(MON._fresh("b", 1000))

    def test_client_errors_capped_per_hour(self):
        MON._ON["sentry"] = True
        sent = []
        with mock.patch.object(MON, "message", lambda *a, **k: sent.append(a) or True):
            for i in range(MON.CLIENT_MAX_HOUR + 5):
                MON.client_error({"msg": f"e{i}"}, now=7200)
            self.assertEqual(len(sent), MON.CLIENT_MAX_HOUR)
            MON.client_error({"msg": "next hour"}, now=10800)
            self.assertEqual(len(sent), MON.CLIENT_MAX_HOUR + 1)


class ServerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        os.environ["DATA_DIR"] = str(self.tmp)
        import server
        self.S = importlib.reload(server)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_failed_builds_push_once(self):
        S, sent = self.S, []
        with mock.patch.object(S, "alert", lambda t, b, **k: sent.append(t)):
            self.assertFalse(S.build_failed("watch (after games)", 1, ""))
            self.assertFalse(S.build_failed("watch", 1, ""))
            self.assertTrue(S.build_failed("watch", 1, ""))            # third in a row
            self.assertFalse(S.build_failed("watch", 1, ""))           # not again for 6 hours
            S.ST["fail_alert_at"] = 0
            S.ST["fail_streak"] = 0
            self.assertTrue(S.build_failed("morning (fresh by 9)", 1, ""))   # a morning build: at once
            S.ST.update(fail_alert_at=0, login=True)
            self.assertFalse(S.build_failed("morning", 1, ""))         # sign-in expired has its own alert
        self.assertEqual(sent, ["Fantasy Hockey: updates are failing"] * 2)

    def test_health_is_open_with_sign_in_on(self):
        S = self.S
        S.AUTH_ON = True
        srv = S.Server(("127.0.0.1", 0), S.Handler)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        try:
            c = http.client.HTTPConnection("127.0.0.1", srv.server_address[1], timeout=5)
            c.request("GET", "/health")
            r = c.getresponse()
            self.assertEqual(r.status, 200)
            self.assertEqual(json.loads(r.read()), {"ok": True, "age_min": None})
            c.request("POST", "/api/client-error", body=json.dumps({"msg": "x"}),
                      headers={"Content-Type": "application/json"})
            r = c.getresponse()
            self.assertEqual((r.status, json.loads(r.read())), (200, {"ok": True}))
            c.request("GET", "/api/status")                             # everything else still needs sign-in
            r = c.getresponse()
            r.read()
            self.assertEqual(r.status, 401)
            c.close()
        finally:
            srv.shutdown()
            srv.server_close()
            S.AUTH_ON = False


if __name__ == "__main__":
    unittest.main()
