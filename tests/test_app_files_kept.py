"""New app code must never make an older copy of the page blank (user, 2026-11-28 2:25 AM: after Snapchat and back the
app showed only the footer). Publishing keeps the earlier app.<code>.js/.css, and the loader/app pieces stay wired."""
import os
import shutil
import sys
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))


class AppFilesKept(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        os.environ["DATA_DIR"] = str(self.tmp)
        import importlib
        import server
        self.S = importlib.reload(server)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _site(self, name, codes):
        d = self.tmp / name
        d.mkdir()
        for i, c in enumerate(codes):
            for ext in ("js", "css"):
                f = d / f"app.{c}.{ext}"
                f.write_text(c)
                os.utime(f, (time.time() - 100 + i, time.time() - 100 + i))
        (d / "index.html").write_text("x")
        return d

    def test_old_versions_carried_forward(self):
        old = self._site("old", ["aaa", "bbb"])
        new = self._site("new", ["ccc"])
        self.S.carry_app_files(old, new)
        names = sorted(p.name for p in new.glob("app.*"))
        self.assertEqual(names, ["app.aaa.css", "app.aaa.js", "app.bbb.css", "app.bbb.js", "app.ccc.css", "app.ccc.js"])
        self.assertEqual((new / "app.ccc.js").read_text(), "ccc")     # the new version is never overwritten

    def test_only_newest_versions_kept(self):
        old = self._site("old", [f"v{i:02d}" for i in range(12)])
        new = self._site("new", ["new"])
        self.S.carry_app_files(old, new, keep=3)
        kept = sorted({p.name.split(".")[1] for p in new.glob("app.*")})
        self.assertEqual(kept, ["new", "v09", "v10", "v11"])

    def test_publish_keeps_previous_shell_working(self):
        live = self._site("sites_live", ["aaa"])
        (self.tmp / "live").symlink_to(live)
        self.S.LIVE = self.tmp / "live"
        new = self._site("work", ["bbb"])
        self.S._publish(new)
        now = self.S.live_dir()
        self.assertTrue((now / "app.aaa.js").exists())
        self.assertTrue((now / "app.bbb.js").exists())

    def test_no_live_folder_is_fine(self):
        new = self._site("new", ["ccc"])
        self.S.carry_app_files(None, new)
        self.S.carry_app_files(self.tmp / "missing", new)
        self.assertEqual(len(list(new.glob("app.*"))), 2)


class LoaderWiring(unittest.TestCase):
    def test_app_marks_itself_up_and_never_reloads_hidden(self):
        js = (ROOT / "web" / "app.js").read_text(encoding="utf-8")
        self.assertIn("window.FH_UP=1", js[-400:])
        self.assertIn("if(document.hidden)return false;", js)

    def test_loader_has_watchdog(self):
        import site_builder
        self.assertIn("window.FH_UP", site_builder.LOADER)
        self.assertIn("s.onerror", site_builder.LOADER)


if __name__ == "__main__":
    unittest.main()
