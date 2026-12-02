"""Two top-level functions with the same name in web/app.js: the later one silently replaces the earlier one everywhere.
2026-12-01: a new lvDay(team) replaced the date helper lvDay(ms), the live scoreboard was asked for dates=undefined,
and Tonight's game tiles disappeared once games started."""
import re
from collections import Counter
from pathlib import Path

KNOWN = {"modal"}   # old player card kept above the redesigned one; the later one is the one in use


def test_no_new_duplicate_top_level_functions():
    src = (Path(__file__).resolve().parent.parent / "web" / "app.js").read_text(encoding="utf-8")
    n = Counter(re.findall(r"^function ([A-Za-z0-9_$]+)\(", src, re.M))
    dup = sorted(k for k, v in n.items() if v > 1 and k not in KNOWN)
    assert not dup, f"duplicate top-level functions in app.js: {dup}"
