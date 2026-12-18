"""Got it on Today's brief holds for the day on every device (server.brief_seen / brief_seen_save, PR for
user 2026-12-18: "i have closed the brief like 20 times tonight and it keeps opening")."""
import importlib
import os
import shutil
import tempfile
from pathlib import Path


def _server():
    tmp = Path(tempfile.mkdtemp())
    os.environ["DATA_DIR"] = str(tmp)
    import server
    return importlib.reload(server), tmp


def test_same_day_adds_newer_day_replaces_older_day_ignored():
    S, tmp = _server()
    try:
        assert S.brief_seen(None, "jack") is None
        assert S.brief_seen_save(None, "jack", {"d": "2026-12-17", "s": ["week:", "look:7"]})["ok"]
        S.brief_seen_save(None, "jack", {"d": "2026-12-17", "s": ["look:9"]})
        assert S.brief_seen(None, "jack") == {"d": "2026-12-17", "s": ["week:", "look:7", "look:9"]}
        S.brief_seen_save(None, "jack", {"d": "2026-12-18", "s": ["news:3"]})
        assert S.brief_seen(None, "jack") == {"d": "2026-12-18", "s": ["news:3"]}
        r = S.brief_seen_save(None, "jack", {"d": "2026-12-17", "s": ["look:1"]})   # a stale phone can't undo today
        assert r["brief"] == {"d": "2026-12-18", "s": ["news:3"]}
        assert S.brief_seen(None, "sam") is None                                        # kept per person
        assert S.brief_seen(5, "jack") is None                                          # and per team
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_bad_input_is_refused():
    S, tmp = _server()
    try:
        assert not S.brief_seen_save(None, "jack", {"d": "tomorrow", "s": []})["ok"]
        assert not S.brief_seen_save(None, "jack", {"d": "2026-12-18", "s": "x"})["ok"]
        S.brief_seen_save(None, "jack", {"d": "2026-12-18", "s": ["x" * 99] * 50})
        v = S.brief_seen(None, "jack")["s"]
        assert len(v) <= 20 and all(len(x) <= 40 for x in v)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
