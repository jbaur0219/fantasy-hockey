"""Trade lab: picking a player keeps the tapped row still (user, 2026-12-18: the page moved abruptly on every pick)."""
from pathlib import Path

JS = (Path(__file__).resolve().parents[1] / "web" / "app.js").read_text(encoding="utf-8")


def test_pick_lists_reanchor_on_tapped_row():
    assert "addEventListener('change',tlPick)" in JS
    assert "addEventListener('change',runTrade)" not in JS
    body = JS[JS.index("function tlPick("):]
    body = body[:body.index("\n}\n")]
    assert "closest('.tl-row')" in body and "runTrade()" in body and "scrollBy(0,dy)" in body
