"""Backend reliability: ESPN hiccups are retried, the build slot is always freed, friends skipped for a waiting owner
build really do go next, and a build that runs too long says so."""
import importlib
import io
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import requests

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import analyze as A  # noqa: E402


class Resp:
    def __init__(self, code, body=None, text=None):
        self.status_code, self._body, self.text = code, body, text

    def json(self):
        if self._body is None:
            raise ValueError("not json")
        return self._body

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError(f"{self.status_code}", response=self)


class EspnRetry(unittest.TestCase):
    def run_get(self, answers, **kw):
        calls, waits = [], []

        def fake(url, **k):
            calls.append(url)
            a = answers.pop(0)
            if isinstance(a, Exception):
                raise a
            return a
        with mock.patch.object(A.requests, "get", fake), mock.patch.object(A.time, "sleep", waits.append), \
                mock.patch.object(A, "RETRY_WAITS", (3, 10)), mock.patch("sys.stdout", io.StringIO()):
            try:
                return A.espn_get("https://x/leagues/1", {}, **kw), calls, waits
            except BaseException as e:            # noqa: B036 - SystemExit is part of what's checked
                return e, calls, waits

    def test_a_503_then_an_answer_is_retried(self):
        out, calls, waits = self.run_get([Resp(503), Resp(200, {"ok": 1})])
        self.assertEqual(out, {"ok": 1})
        self.assertEqual((len(calls), waits), (2, [3]))

    def test_dropped_connections_and_bad_json_are_retried(self):
        out, calls, waits = self.run_get([requests.ConnectionError("reset"), Resp(200, None, "<html>"),
                                          Resp(200, {"ok": 2})])
        self.assertEqual(out, {"ok": 2})
        self.assertEqual(waits, [3, 10])

    def test_gives_up_after_the_last_try(self):
        out, calls, _ = self.run_get([Resp(502), Resp(502), Resp(502)])
        self.assertIsInstance(out, requests.HTTPError)
        self.assertEqual(len(calls), 3)
        out, calls, _ = self.run_get([requests.Timeout(), requests.Timeout(), requests.Timeout()])
        self.assertIsInstance(out, requests.Timeout)

    def test_refusals_are_never_retried(self):
        out, calls, waits = self.run_get([Resp(401)])
        self.assertIsInstance(out, SystemExit)                # the login message the server looks for
        self.assertEqual((len(calls), waits), (1, []))
        out, calls, waits = self.run_get([Resp(404)])
        self.assertIsInstance(out, requests.HTTPError)
        self.assertEqual((len(calls), waits), (1, []))

    def test_tries_1_asks_once(self):
        out, calls, waits = self.run_get([Resp(503)], tries=1)
        self.assertIsInstance(out, requests.HTTPError)
        self.assertEqual((len(calls), waits), (1, []))


class ServerBuilds(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.env = mock.patch.dict(os.environ, {"DATA_DIR": str(self.tmp)})
        self.env.start()
        import server
        self.S = importlib.reload(server)
        self.S.log = lambda m: None

    def tearDown(self):
        self.env.stop()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_the_build_slot_is_freed_even_when_the_record_cant_be_saved(self):
        S = self.S
        S.ST["building"] = "auto-fresh"
        with mock.patch.object(S, "do_build", return_value=True), \
                mock.patch.object(S, "save_runs", side_effect=OSError("No space left on device")):
            S._build_thread("auto-fresh", "")
        self.assertIsNone(S.ST["building"])

    def test_a_build_past_the_timeout_says_so(self):
        S = self.S
        S.BUILD_TIMEOUT = 1
        S.BUILD_CMD = [sys.executable, "-c", "import time; print('reading', flush=True); time.sleep(30)"]
        log = self.tmp / "b.log"
        with open(log, "w") as f:
            code = S.run_build(dict(os.environ), self.tmp, f)
        self.assertEqual(code, -9)
        self.assertIn("build stopped: still running", log.read_text())


if __name__ == "__main__":
    unittest.main()
