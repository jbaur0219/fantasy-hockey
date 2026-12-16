"""Opening moment (2026-12-16, Jack picked "B · Alive"): a real open of Today rises in like the sign-in page and the
scores roll up; it never replays on a background reload, a tab switch or with reduced motion."""
from pathlib import Path

import site_builder

ROOT = Path(__file__).resolve().parents[1]
JS = (ROOT / "web" / "app.js").read_text(encoding="utf-8")
CSS = (ROOT / "web" / "app.css").read_text(encoding="utf-8")


def test_only_a_real_open_of_today_plays_it():
    i = JS.index("function opIntro(){")
    body = JS[i:JS.index("\n}", i)]
    for guard in ("RM", "window.FH_RELOAD", "document.hidden", "UI.view!=='today'"):
        assert guard in body
    assert "R.classList.remove('op-play')" in body           # comes off, so a later re-render never replays it
    assert "bootSafe(opIntro,'opIntro')" in JS
    assert "window.FH_RELOAD=1" in site_builder.LOADER       # the quiet reload that swaps in newer data


def test_nav_and_tab_bar_never_move_and_reduced_motion_is_still():
    block = CSS[CSS.index("/* Opening moment"):]
    assert "#bnav" not in block and "#gnav" not in block
    assert "prefers-reduced-motion:reduce" in block
