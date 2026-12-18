"""Ask Ryft (2026-12-18, Jack picked "A: Ask sheet"): tap-to-ask questions answered from the page's own numbers, free.
Scout gets facts only, the nav bar carries Ryft's mark, and nothing calls out to an AI."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
JS = (ROOT / "web" / "app.js").read_text(encoding="utf-8")
CSS = (ROOT / "web" / "app.css").read_text(encoding="utf-8")


def _block():
    i = JS.index("var AK={log:[]")
    return JS[i:JS.index("function bfHtml(){", i)]


def test_answers_come_from_page_data_never_a_request():
    b = _block()
    assert "fetch(" not in b and "XMLHttpRequest" not in b
    for fn in ("akAdd", "akWeek", "akHot", "akGoalie", "akLuck", "akTrade", "akThin", "akPlayer"):
        assert "function " + fn + "(" in b


def test_scout_asks_no_picks():
    b = _block()
    assert "{id:'trade',q:'Who should I trade for?',qs:null}" in b      # a trade pick has no Scout wording
    i = b.index("function akPlayer(")
    body = b[i:b.index("\nfunction ", i + 10)]
    assert "if(!sc){" in body and "v:sc?p.n:v" in body                  # verdicts only off Scout


def test_nav_has_ryft_mark_and_sheet_is_wired():
    assert "ak.id='akbtn'" in JS and "aria-label','Ask Ryft'" in JS
    assert "t.closest('#akbtn')" in JS and "bx.classList.add('ak-box')" in JS
    assert ".ak-tray{position:sticky;bottom:0" in CSS


def test_move_risk_is_shared_with_the_move_card():
    assert "risk=mvRisk(m);" in JS and "risk:mvRisk(m)" in JS
