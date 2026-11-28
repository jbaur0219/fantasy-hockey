"""The app's first draw must run after every top-level variable in web/app.js has its value.

2026-11-28: the boot render sat in the middle of app.js, before `var LIVE=...`. Opening the app while one of your
games was on made the Today tab read LIVE.pts while LIVE was still undefined, and the app couldn't start at all.
"""
import re
from pathlib import Path

JS = (Path(__file__).resolve().parents[1] / "web" / "app.js").read_text(encoding="utf-8").split("\n")


def _line(pat):
    return next(i for i, l in enumerate(JS) if re.match(pat, l))


def test_boot_runs_after_every_top_level_var():
    boot = _line(r"\[\['overview',overview\]")
    last_var = max(i for i, l in enumerate(JS) if l.startswith("var "))
    assert boot > last_var, f"boot render on line {boot + 1} runs before `{JS[last_var][:40]}` on line {last_var + 1}"


def test_no_bare_render_calls_at_top_level():
    for i, l in enumerate(JS):
        assert not re.match(r"(overview|rosterRender|gameplanRender|appStart|lvStart)\(\);", l), f"unguarded boot call on line {i + 1}"
