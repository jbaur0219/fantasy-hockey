"""The public privacy policy App Store Connect links to (/privacy)."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import privacy  # noqa: E402
import server  # noqa: E402


def test_privacy_is_open_without_sign_in():
    assert server.is_open("/privacy")


def test_page_says_what_is_kept_and_how_to_delete():
    html = privacy.page(contact="")
    for words in ("scrypt", "espn_s2", "Delete account", "Railway", "not made by", "Updated "):
        assert words in html
    assert "{BODY}" not in html and "{UPDATED}" not in html
    assert "TestFlight" in html                      # no contact set: points to TestFlight feedback


def test_contact_email_comes_from_the_variable():
    html = privacy.page(contact="help@example.com")
    assert 'mailto:help@example.com' in html
