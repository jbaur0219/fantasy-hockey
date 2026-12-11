"""Nightly backups (backup.py): pack -> encrypt -> upload, skip when unchanged, keep 14 days, restore (by hand and on an
empty volume), and the switch to CREDS_KEY keeping logins made with the volume's creds.key."""
import datetime as dt
import json
import os
import re
import shutil
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock
from urllib.parse import parse_qs, unquote, urlparse

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import backup as B  # noqa: E402

from cryptography.fernet import Fernet  # noqa: E402


class FakeS3(BaseHTTPRequestHandler):
    """Just enough S3 (path style, ListObjectsV2 with 2 keys a page) to drive backup.py; checks a signature is sent."""
    store = {}

    def log_message(self, *a):
        pass

    def _key(self):
        u = urlparse(self.path)
        parts = unquote(u.path).lstrip("/").split("/", 1)
        return parts[0], (parts[1] if len(parts) > 1 else ""), parse_qs(u.query)

    def _ok(self, code=200, body=b""):
        self.send_response(code)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_PUT(self):
        assert self.headers["Authorization"].startswith("AWS4-HMAC-SHA256 Credential=kid/")
        _, k, _ = self._key()
        self.store[k] = self.rfile.read(int(self.headers["Content-Length"]))
        self._ok()

    def do_DELETE(self):
        _, k, _ = self._key()
        self.store.pop(k, None)
        self._ok(204)

    def do_GET(self):
        _, k, q = self._key()
        if k:
            return self._ok(200, self.store[k]) if k in self.store else self._ok(404, b"NoSuchKey")
        keys = sorted(x for x in self.store if x.startswith(q.get("prefix", [""])[0]))
        start = int(q.get("continuation-token", ["0"])[0])
        page = keys[start:start + 2]
        nxt = (f"<NextContinuationToken>{start + 2}</NextContinuationToken>" if start + 2 < len(keys) else "")
        xml = ('<?xml version="1.0"?><ListBucketResult xmlns="http://s3.amazonaws.com/doc/2006-03-01/">'
               + "".join(f"<Contents><Key>{x}</Key></Contents>" for x in page) + nxt + "</ListBucketResult>")
        self._ok(200, xml.encode())


class BackupTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.srv = ThreadingHTTPServer(("127.0.0.1", 0), FakeS3)
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()

    def setUp(self):
        FakeS3.store.clear()
        self.tmp = Path(tempfile.mkdtemp())
        self.env = {"BACKUP_ENDPOINT": f"http://127.0.0.1:{self.srv.server_address[1]}", "BACKUP_BUCKET": "fhb",
                    "BACKUP_KEY_ID": "kid", "BACKUP_SECRET": "sec", "CREDS_KEY": Fernet.generate_key().decode()}
        d = self.d = self.tmp / "data"
        (d / "history").mkdir(parents=True)
        (d / "users.json").write_text('{"jack": {}}')
        (d / "espn_links.json").write_text('{"jack": {"c": "token"}}')
        (d / "history" / "lifetime.json").write_text('{"n": 0}')
        (d / "sites" / "1").mkdir(parents=True)
        (d / "sites" / "1" / "index.html").write_text("page")
        os.symlink(d / "sites" / "1", d / "live")
        (d / "work").mkdir()
        (d / "work" / "snapshot.json.gz").write_bytes(b"x" * 5000)
        (d / "runs.json.tmp").write_text("half")
        (d / "teams" / "557638258-2" / "state").mkdir(parents=True)
        (d / "teams" / "557638258-2" / "state" / "keep.json").write_text("[]")
        (d / "teams" / "557638258-2" / "sites").mkdir()

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def day(self, i):
        return dt.date(2026, 12, 1) + dt.timedelta(days=i)

    def test_settings(self):
        self.assertIsNone(B.config({}))
        self.assertEqual(B.missing({"CREDS_KEY": "x"}), ["BACKUP_ENDPOINT", "BACKUP_BUCKET", "BACKUP_KEY_ID", "BACKUP_SECRET"])
        c = B.config(dict(self.env, BACKUP_ENDPOINT="s3.us-east-005.backblazeb2.com/"))
        self.assertEqual((c["endpoint"], c["region"]), ("https://s3.us-east-005.backblazeb2.com", "us-east-005"))
        self.assertEqual(B.config(dict(self.env, BACKUP_ENDPOINT="https://abc.r2.cloudflarestorage.com"))["region"], "auto")

    def test_signature_matches_botocore(self):
        """Known answers, cross-checked against botocore's S3SigV4Auth (2026-12-11), incl. an odd continuation token."""
        c = {"endpoint": "https://s3.us-east-005.backblazeb2.com", "bucket": "fh-backups", "key_id": "005abc",
             "secret": "K005secret/xyz+", "region": "us-east-005"}
        t = dt.datetime(2026, 12, 11, 9, 0, 0, tzinfo=dt.timezone.utc)
        u, h = B._sign(c, "PUT", "backups/fh-2026-12-11.tar.gz.enc", None, b"hello", now=t)
        self.assertTrue(h["Authorization"].endswith("a64ba0aa3704ba00d7bf52c613a0220a4cf9a7f7978f17c9040afacdf96abefe"))
        u, h = B._sign(c, "GET", "", {"list-type": "2", "prefix": "backups/", "continuation-token": "a/b=c+d"}, now=t)
        self.assertEqual(u, "https://s3.us-east-005.backblazeb2.com/fh-backups"
                            "?continuation-token=a%2Fb%3Dc%2Bd&list-type=2&prefix=backups%2F")
        self.assertTrue(h["Authorization"].endswith("887e6dd41ed721a667c08d71889223f14ea5e55f34e1df654b3a394e588bc8ba"))

    def test_pack_leaves_out_rebuildable_and_is_repeatable(self):
        a = B.pack(self.d)
        self.assertEqual(a, B.pack(self.d))                         # same bytes when nothing changed
        out = self.tmp / "out"
        B.unpack(a, out)
        got = sorted(str(p.relative_to(out)) for p in out.rglob("*") if p.is_file())
        self.assertEqual(got, ["espn_links.json", "history/lifetime.json", "teams/557638258-2/state/keep.json",
                               "users.json"])

    def test_nightly_upload_skip_and_14_days(self):
        for i in range(20):
            if i not in (3, 4):                                         # nothing changed on nights 3 and 4
                (self.d / "history" / "lifetime.json").write_text(json.dumps({"n": i}))
            r = B.run(self.d, self.day(i), env=self.env)
            self.assertTrue(r["ok"], r)
            self.assertEqual(r["skipped"], i in (3, 4))
        names = B.listing(B.config(self.env))                         # paged listing (2 a page)
        self.assertEqual(names[-1], "fh-2026-12-20.tar.gz.enc")
        self.assertEqual(names[0], "fh-2026-12-06.tar.gz.enc")        # older than 14 days gone
        self.assertNotIn(b"lifetime", FakeS3.store["backups/" + names[-1]])   # encrypted, not readable
        self.assertIn("uploaded", B.report(self.d, env=self.env))
        self.assertTrue(B.done_today(self.d, self.day(19)))

    def test_newest_kept_even_when_old(self):
        self.assertEqual(B.expired(["fh-2026-01-01.tar.gz.enc", "fh-2026-01-02.tar.gz.enc"], dt.date(2026, 6, 1)),
                         ["fh-2026-01-01.tar.gz.enc"])

    def test_restore_newest_and_refusals(self):
        B.run(self.d, self.day(0), env=self.env)
        (self.d / "history" / "lifetime.json").write_text('{"n": 1}')
        B.run(self.d, self.day(1), env=self.env)
        out = self.tmp / "new"
        r = B.restore(out, env=self.env)
        self.assertEqual(r["name"], "fh-2026-12-02.tar.gz.enc")
        self.assertEqual(json.loads((out / "history" / "lifetime.json").read_text()), {"n": 1})
        with self.assertRaises(B.BackupError):
            B.restore(out, env=self.env)                               # holds accounts now
        r = B.restore(out, env=self.env, name="fh-2026-12-01.tar.gz.enc", force=True)
        self.assertEqual(json.loads((out / "history" / "lifetime.json").read_text()), {"n": 0})
        with self.assertRaisesRegex(B.BackupError, "different CREDS_KEY"):
            B.restore(self.tmp / "x", env=dict(self.env, CREDS_KEY=Fernet.generate_key().decode()))

    def test_restore_from_downloaded_file(self):
        B.run(self.d, self.day(0), env=self.env)
        f = self.tmp / "fh-2026-12-01.tar.gz.enc"
        f.write_bytes(FakeS3.store["backups/fh-2026-12-01.tar.gz.enc"])
        r = B.restore(self.tmp / "y", file=f, env={"CREDS_KEY": self.env["CREDS_KEY"]})
        self.assertEqual(r["files"], 4)

    def test_auto_restore_only_on_empty_volume(self):
        B.run(self.d, self.day(0), env=self.env)
        empty = self.tmp / "empty"
        empty.mkdir()
        self.assertEqual(B.auto_restore(empty, log=lambda m: None, env=self.env)["files"], 4)
        self.assertIsNone(B.auto_restore(empty, log=lambda m: None, env=self.env))      # in use now
        other = self.tmp / "other"
        self.assertIsNone(B.auto_restore(other, log=lambda m: None, env=dict(self.env, BACKUP_RESTORE="0")))
        self.assertFalse((other / "users.json").exists())

    def test_unsafe_paths_refused(self):
        import io
        import tarfile
        import gzip
        raw = io.BytesIO()
        with tarfile.open(fileobj=raw, mode="w") as t:
            ti = tarfile.TarInfo("../evil.txt")
            ti.size = 1
            t.addfile(ti, io.BytesIO(b"x"))
        with self.assertRaises(B.BackupError):
            B.unpack(gzip.compress(raw.getvalue()), self.tmp / "z")
        self.assertFalse((self.tmp / "evil.txt").exists())

    def test_off_and_failures(self):
        r = B.run(self.d, self.day(0), env={})
        self.assertFalse(r["ok"])
        self.assertEqual(r["fails"], 0)                                 # not set up is not a failure
        self.assertIn("BACKUP_BUCKET", B.report(self.d, env={}))
        bad = dict(self.env, BACKUP_ENDPOINT="http://127.0.0.1:9")      # nothing listening
        with mock.patch.object(B.time, "sleep"):
            self.assertEqual(B.run(self.d, self.day(1), env=bad)["fails"], 1)
            self.assertEqual(B.run(self.d, self.day(2), env=bad)["fails"], 2)
        self.assertIn("FAILED", B.report(self.d, env=bad))


class CredsKeySwitchTest(unittest.TestCase):
    """Adding CREDS_KEY after creds.key was made: saved logins and connect bookmarks keep working."""

    def test_old_logins_still_open(self):
        import espn_link as EL
        d = Path(tempfile.mkdtemp())
        try:
            with mock.patch.dict(os.environ, {"CREDS_KEY": ""}):
                old = EL.Links(d)
                blob = old.fernet().encrypt(b"secret")
                tok = old.token("jack")
            self.assertTrue((d / "creds.key").exists())
            with mock.patch.dict(os.environ, {"CREDS_KEY": Fernet.generate_key().decode()}):
                new = EL.Links(d)
                self.assertEqual(new.fernet().decrypt(blob), b"secret")
                self.assertEqual(new.token_name(tok), "jack")
                fresh = new.fernet().encrypt(b"new")
                self.assertEqual(Fernet(os.environ["CREDS_KEY"].encode()).decrypt(fresh), b"new")
        finally:
            shutil.rmtree(d, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
