"""Ryft Control (/admin/control): the owner's at-a-glance status page (user, 2026-12-16). Owner only, never shows a
secret's value, reads only what the server already has, and every row turns amber or red when something is wrong."""
import http.client
import importlib
import json
import os
import shutil
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import control as C


def facts(**kw):
    now = time.time()
    F = {"now": now, "boot": now - 86400 * 2, "repo": "x/y",
         "owner": {"age_min": 5, "building": False, "last_error": None, "login_expired": False,
                   "runs": [{"at": now - 300, "reason": "keep-fresh", "ok": True}]},
         "friends": [], "daily": {"state": "sent", "sent_at": now - 3600, "hour_text": "11 AM"},
         "backup": {"missing": [], "last": {"at": now - 3600 * 10, "ok": True, "bytes": 2_000_000, "name": "f"},
                    "last_ok": now - 3600 * 10, "fails": 0, "keep_days": 14, "bucket": "b"},
         "errors": [], "sentry": {"dsn": True, "on": True}, "uptime": {"last_at": now - 60},
         "deploy": {"sha": "abcdef1234"}, "disk": {"free": 4e9, "total": 5e9},
         "espn": {"set": True, "expired": False, "league": "1", "team": 1},
         "push": {"on": True, "phones": 1, "recent": []}, "apns": {"configured": False}, "secrets": []}
    F.update(kw)
    return F


def states(F):
    return {r["key"]: r["state"] for r in C.today_rows(F) + C.service_rows(F)}


class RowTests(unittest.TestCase):
    def test_all_good(self):
        F = facts()
        st = states(F)
        self.assertNotIn("amber", st.values())
        self.assertNotIn("red", st.values())
        self.assertEqual(C.summary(F, C.today_rows(F), C.service_rows(F))[1], "Everything's running")

    def test_problems_turn_amber_or_red(self):
        now = time.time()
        F = facts(daily={"state": "missed", "why": "no phone is linked"},
                  owner={"age_min": 20 * 60, "login_expired": True, "runs": []},
                  backup={"missing": [], "last": {"at": now, "ok": False, "error": "boom"}, "fails": 2},
                  errors=[{"at": now - 10, "text": "build FAILED"}], disk={"free": 1, "total": 100})
        st = states(F)
        self.assertEqual(st["daily"], "amber")
        self.assertEqual(st["team"], "red")
        self.assertEqual(st["backup"], "red")
        self.assertEqual(st["errors"], "amber")
        self.assertEqual(st["railway"], "amber")
        self.assertEqual(st["espn"], "red")
        state, title, sub, _ = C.summary(F, C.today_rows(F), C.service_rows(F))
        self.assertEqual(state, "red")
        self.assertIn("things need a look", title)

    def test_not_set_up_is_gray_not_a_problem(self):
        F = facts(backup={"missing": ["BACKUP_BUCKET"]}, sentry={"dsn": False, "on": False}, uptime={})
        F["boot"] = F["now"] - 60
        st = states(F)
        self.assertEqual(st["backup"], "gray")
        self.assertEqual(st["sentry"], "gray")
        self.assertEqual(st["betterstack"], "gray")
        self.assertEqual(st["apns"], "gray")

    def test_secret_values_never_shown(self):
        env = {"SENTRY_DSN": "https://secret-value@sentry", "ESPN_2": "s2-secret", "AUTH": "1", "SEND_ALERTS": "0"}
        got = dict(C.secrets_set(env))
        self.assertTrue(got["SENTRY_DSN"])
        self.assertTrue(got["ESPN_S2"])               # the old name counts
        self.assertTrue(got["AUTH"])
        self.assertFalse(got["SEND_ALERTS"])          # a switch that is off is "not set"
        html = C.page(facts(secrets=C.secrets_set(env)))
        self.assertNotIn("secret-value", html)
        self.assertNotIn("s2-secret", html)

    def test_page_escapes_error_text(self):
        html = C.page(facts(errors=[{"at": time.time(), "text": "<script>x</script>"}]))
        self.assertNotIn("<script>x</script>", html)


class ServerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp())
        cls.old = {k: os.environ.get(k) for k in ("DATA_DIR", "AUTH")}
        os.environ["DATA_DIR"] = str(cls.tmp)
        os.environ.pop("AUTH", None)
        import server
        cls.S = importlib.reload(server)

    @classmethod
    def tearDownClass(cls):
        for k, v in cls.old.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_errors_logged_and_kept(self):
        S = self.S
        S.log("build FAILED (1) after 3s\nlong tail")
        S.log("published fine")
        rows = S.recent_errors()
        self.assertEqual(rows[-1]["text"], "build FAILED (1) after 3s")
        self.assertFalse(any("published" in r["text"] for r in rows))
        self.assertTrue((self.tmp / "recent_errors.json").exists())

    def test_facts_and_page_build_on_an_empty_volume(self):
        F = self.S.control_facts()
        html = C.page(F)
        self.assertIn("Ryft Control", html)
        json.dumps(F)                                  # plain values only

    def test_owner_only(self):
        srv = self.S.ThreadingHTTPServer(("127.0.0.1", 0), self.S.Handler)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        try:
            c = http.client.HTTPConnection("127.0.0.1", srv.server_address[1], timeout=5)
            c.request("GET", "/admin/control")
            r = c.getresponse()
            r.read()
            self.assertEqual(r.status, 404)            # signed out: the page doesn't exist
            c.request("GET", "/health", headers={"User-Agent": "Better Stack Better Uptime Bot"})
            c.getresponse().read()
            self.assertIsNotNone(self.S.UPTIME_HIT["last_at"])
        finally:
            srv.shutdown()

    def test_iphone_app_loads_it_from_the_server(self):
        """In the iPhone app /admin/control is not a page of the app (it lives at capacitor://localhost), so going there
        drew a black screen that froze (user, 2026-12-18). The app fetches it from the server with its token instead
        and shows it over Settings; the frame's Back hands control back to the app."""
        from pathlib import Path
        js = (Path(__file__).resolve().parents[1] / "web" / "app.js").read_text(encoding="utf-8")
        self.assertIn("if(go&&NATIVE&&/^\\/admin\\//.test(go.getAttribute('data-go'))){natPage(", js)
        self.assertIn("RYFT.srv(RYFT.api+p", js)
        self.assertIn("window.pnBack=function(){try{parent.natPageClose(", js)
        self.assertIn("env(safe-area-inset-top)", C.page(self.S.control_facts()))   # the frame swaps it for a number


if __name__ == "__main__":
    unittest.main()
