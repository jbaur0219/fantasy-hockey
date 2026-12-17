"""Updates go in mid-task and keep your place (user, 2026-12-16: the app updated in the Trade lab and reset everything;
"i am fine updating mid task i just was wondering if they could update during the task seemlessly ... this goes for any page").

Checked in a real browser (Trade lab picks + Get tab + scroll, Swap lab picks, matchup sheet with a player card pushed
over it). These keep the wiring from quietly coming apart.
"""
import re
from pathlib import Path

JS = (Path(__file__).resolve().parents[1] / "web" / "app.js").read_text(encoding="utf-8")


def body(name):
    i = JS.index("function " + name + "(")
    return JS[i:JS.index("\nfunction ", i + 1)]


def test_updates_no_longer_wait_for_idle_or_a_closed_sheet():
    q = body("updQuiet")
    assert "modal" not in q and "120000" not in q and "5000" not in q
    assert "document.hidden" in q and "UPD.down" in q and "INPUT|TEXTAREA|SELECT" in q


def test_reload_saves_and_restores_the_whole_page():
    assert "updSnap()" in body("updApply")
    s = body("updStart")
    assert "updRestore(s.s)" in s and "updSheet(s.s.sh)" in s
    assert s.index("updRestore(s.s)") < s.index("window.scrollTo") < s.index("updSheet(s.s.sh)")


def test_snapshot_covers_lab_picks_fields_and_sheets():
    s = body("updSnap")
    for k in ("input,select,textarea", "details", "getList", "muPage", "gmBody", "st-box", "UPD.pc"):
        assert k in s
    assert re.search(r"WI:function\(\)\{return WI;\}", JS) and "TF:function(){return TF;}" in JS
    assert "UPD.pc=p.id" in body("modal") or "UPD.pc=p.id" in JS


def test_a_sheet_put_back_with_no_motion_can_still_be_pulled_down():
    """2026-12-16 "the app has frozen up on me": a sheet put back after an update reload (updSheet opens it with RM on)
    skipped sheetDrag, so it couldn't be swiped away and the page behind stayed locked."""
    s = body("sheetOpen")
    assert s.index("sheetDrag(bx)") < s.index("if(RM)")
    assert "RM=true" in body("updSheet")


def test_new_data_goes_in_place_without_a_reload():
    """2026-12-17: two data updates in the Trade lab reloaded the app twice, jumped the scroll and froze it. New data is
    now swapped into the open page (updSwap); only a failed swap falls back to a reload. Checked in a real browser: the
    swapped page matches a fresh load of the same data on every tab and in the open matchup sheet."""
    a = body("updApply")
    assert "updData()" in a and a.index("updData()") < a.index("location.reload")
    w = body("updSwap")
    assert "location.reload" not in w
    for need in ("allBuild()", "worstBuild()", "LK.sync()", "BC={}", "BCR={}", "TFC={}", "NEEDC=null", "updSnap()",
                 "updRestore(snap)", "uiLayout", "window.scrollTo(0,y)"):
        assert need in w, need
    assert "location.reload" in body("updData")      # the fallback


def test_new_app_code_waits_for_your_return():
    c = body("updCheck")
    assert "UPD.cw=" in c and "UPD.want={k:'data'" in c and "{k:'code'" not in c.split("UPD.cw=")[0]
    assert "UPD.cw" in body("updStart") and "UPD.hid" in body("updStart")
    assert "history.scrollRestoration='manual'" in body("updStart")
