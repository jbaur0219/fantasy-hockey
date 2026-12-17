"""Ryft's public track record (/record, trackrecord.py): scoring, merging teams, and nothing private on the page."""
import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import trackrecord as TR  # noqa: E402

NOV21 = 1795291200000      # 2026-11-21 noon ET


def mv(mp, result, add, drop, actual, pair=None, day="Sat Nov 21"):
    return {"mp": mp, "day": day, "logged": NOV21, "result": result, "add": {"n": add, "id": 1}, "drop": {"n": drop, "id": 2},
            "actual": actual, "pair": pair}


ROWS = [
    mv(8, "done", "Frank Nazar", "Trevor Zegras", 6.6, pair=5.0),        # made: Ryft side uses the two-player number
    mv(8, "missed", "Sam Rinzel", "Tom Wilson", 5.2, day="Mon Nov 16"),
    mv(8, "missed", "Nikita Tolopilo", "Adin Hill", -6.6, day="Sun Nov 22"),
    mv(8, "hidden", "Small Move", "Other Guy", 9.0),                     # never shown: never counted
    mv(8, "missed", "Not Yet", "Scored", None),                          # not scored yet
    mv(9, "done", "Ben Kindel", "Pavel Mintyukov", 1.0, pair=2.0, day="Mon Nov 23"),
]


def test_team_weeks_scores_like_the_today_card():
    w8, w9 = TR.team_weeks(ROWS, 9)
    assert w8["week"] == 8 and not w8["live"] and w9["live"]
    assert w8["picks"] == 3 and w8["ahead"] == 2
    assert w8["ryft"] == round(5.0 + 5.2 - 6.6, 1)                    # pair for the made move, never the counted 6.6
    assert w8["did"] == 6.6 and w8["made"] == 1                         # what the manager really banked
    assert w8["moves"][0] == {"add": "Sam Rinzel", "drop": "Tom Wilson", "pts": 5.2, "made": False}
    assert all(m["add"] != "Small Move" for m in w8["moves"])
    assert w8["span"] == "Nov 16\u201322"


def test_span_across_months():
    assert TR._span([__import__("datetime").date(2026, 12, 2)]) == "Nov 30\u2013Dec 6"


def test_merge_averages_team_weeks_and_hero_skips_the_live_week():
    a = TR.team_weeks(ROWS, 9)
    b = [{"week": 8, "span": "Nov 16\u201322", "live": False, "picks": 2, "ahead": 1, "ryft": 4.0, "did": 0.0, "made": 0,
          "moves": [{"add": "Sam Rinzel", "drop": "Tom Wilson", "pts": 7.0, "made": True}]}]
    S = TR.merge([a, b])
    assert S["n_weeks"] == 1 and S["picks"] == 5
    assert S["per_week"] == round((3.6 + 4.0) / 2, 1)
    assert S["did_week"] == round((6.6 + 0) / 2, 1)
    w8 = [w for w in S["weeks"] if w["week"] == 8][0]
    assert w8["teams"] == 2 and w8["best"]["pts"] == 7.0               # same pick in two leagues listed once, best score
    assert [w["week"] for w in S["weeks"]] == [9, 8]                    # newest first
    assert not S["so_far"]


def test_only_live_week_says_so_far():
    S = TR.merge([TR.team_weeks(ROWS, 8)])
    assert S["so_far"] and S["per_week"] is not None


def test_write_keeps_players_and_points_only(tmp_path, monkeypatch):
    monkeypatch.setenv("FH_STATE_DIR", str(tmp_path))
    rows = [dict(r, conf="strong", why1="Your Team Name needs a C", expected=2.0) for r in ROWS]
    TR.write(rows, 9, 1)
    raw = (tmp_path / "history" / TR.FILE).read_text(encoding="utf-8")
    assert "Your Team Name" not in raw and "why1" not in raw
    assert set(json.loads(raw)) == {"updated", "cur", "weeks"}


def test_page_renders_and_escapes():
    S = TR.merge([TR.team_weeks(ROWS + [mv(9, "missed", "<script>x", "Y", 1.0)], 9)])
    html = TR.page(S)
    assert "<script>x" not in html and "&lt;script&gt;x" in html
    assert "Best: Rinzel for Wilson +5.2" in html
    assert "LIVE" in html and "og:title" in html
    assert "never a team, league or manager" in html


def test_empty_page():
    html = TR.page(TR.merge([]))
    assert "still being scored" in html


def test_collect_skips_broken_files(tmp_path):
    good = tmp_path / "a.json"
    good.write_text(json.dumps({"weeks": TR.team_weeks(ROWS, 9)}))
    bad = tmp_path / "b.json"
    bad.write_text("{nope")
    assert TR.collect([good, bad, tmp_path / "missing.json"])["picks"] == 3           # finished weeks only: week 9 is still live


def test_record_is_open_without_sign_in():
    src = open(os.path.join(os.path.dirname(__file__), "..", "server.py"), encoding="utf-8").read()
    assert '"/record", "/api/record"' in src
