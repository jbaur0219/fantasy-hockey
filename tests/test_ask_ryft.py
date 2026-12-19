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


def test_opening_never_runs_the_league_wide_trade_search():
    """user, 2026-12-19: tapping Ask Ryft "is pretty clunky and slows down the app". Its first open used to weigh every
    deal with every team (22 s at 4x CPU) before the sheet could appear. The search now runs in slices (tfWarm) and the
    sheet only reads it once it is done."""
    b = _block()
    i = b.index("function akStart(){")
    start = b[i:b.index("\nfunction ", i + 10)]
    assert "x.id!=='trade'||tfAllDone()" in start and "akWaitHint()" in start
    assert "tfWarm(true,akTfReady)" in b and "akWaitCard()" in b
    assert "function tfWarm(" in JS and "function tfStep(" in JS
    assert "bootSafe(tfWarm,'tfWarm')" in JS                     # warmed in the background after launch and each update


def test_lineup_values_each_player_once():
    i = JS.index("function lnPick(")
    body = JS[i:JS.index("\nfunction lineup(", i)]
    assert "sort(dn)" in body and "sort(function(x,y){return val(" not in body


def test_answers_have_a_way_back_and_the_tray_never_repeats_a_question():
    """user, 2026-12-19: tap the Ryft logo to go back; no duplicate questions under the answer and in the tray."""
    b = _block() if "function akHome(" in _block() else JS
    assert "data-akhome=\"1\"" in JS and "function akHome(" in JS and "t.closest('.ak-hl.on')" in JS
    i = JS.index("function akChips(){")
    chips = JS[i:JS.index("\n}", i)]
    assert "data-akq" not in chips and "data-akpick" in chips
