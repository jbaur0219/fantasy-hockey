"""Screens open instantly (2026-12-15): the app draws from the phone's last copy instead of waiting on the network.

- The service worker serves the app page from the phone and refreshes it in the background, but only ever keeps the
  app's own page (it names FH_CODE), never a sign-in redirect or a notice page.
- The loader draws the phone's copy of data.json after a short grace, hands newer data to the app (window.FHFresh),
  and still sends a signed-out phone to sign in.
- The app drops those copies on sign out and on a team switch.
"""
import re
from pathlib import Path

import pwa
import site_builder

JS = (Path(__file__).resolve().parents[1] / "web" / "app.js").read_text(encoding="utf-8")
CSS = (Path(__file__).resolve().parents[1] / "web" / "app.css").read_text(encoding="utf-8")


def test_page_comes_from_the_phone_but_only_the_apps_own_page_is_kept():
    sw = pwa.SW
    assert "caches.match(home)" in sw
    assert "!resp.redirected" in sw and sw.count("FH_CODE") >= 2     # kept only if it is the app page; checked when served


def test_versioned_side_files_are_cached_by_version():
    assert re.search(r"gamelog\|pool", pwa.SW) and "searchParams.get('v')" in pwa.SW


def test_loader_draws_the_saved_copy_and_hands_over_the_newest():
    L = site_builder.LOADER
    assert "caches.match(new URL('data.json'" in L
    assert "GRACE" in L and "window.FHFresh" in L
    assert "location.replace('login')" in L                     # signed out: still goes to sign in
    assert "2*864e5" in L                                       # a copy older than 2 days is never shown
    assert 'id="fhsk"' in L and "#fhsk" in CSS                  # first-ever open: skeleton, not a blank page


def test_app_takes_fresh_data_and_forgets_copies_on_sign_out_and_team_switch():
    assert "window.FHFresh=function" in JS
    assert re.search(r"k==='out'\)\{updForget\(\)", JS)
    assert re.search(r"j&&j\.ok\)\{var go=function\(\)\{location\.reload\(\);\};updForget\(\)", JS)


def test_no_spinner_loading_rows_left():
    assert 'spin"></span>Loading' not in JS
