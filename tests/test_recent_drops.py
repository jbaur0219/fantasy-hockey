"""Players you just dropped are never pitched back unless something truly changed (recentdrops.py).

User, 2026-12-18: Today's brief said "Worth a look: Dmitri Simashev" the night he dropped Simashev on Ryft's own advice,
with every move of the week used: "I just dropped [him] based on the move it told me to make"."""
import json

import recentdrops as RD
import streams as STR

NOW = 1797600000000          # Dec 18 2026
DAY = 86400 * 1000


def _fa(**kw):
    p = {"id": 44, "n": "Dmitri Simashev", "grp": "D", "tm": "UTA", "ev": "D2", "ppu": 2, "inj": "ACTIVE", "rl": "D2 / PP2",
         "out": 1.4}
    p.update(kw)
    return p


def _run(tmp_path, monkeypatch, sd, raw=None, logs=None, plan=None, now=NOW):
    monkeypatch.setenv("FH_STATE_DIR", str(tmp_path))
    if plan is not None:
        (tmp_path / "plan_state.json").write_text(json.dumps(plan))
    return RD.update(sd, raw, 3, now, logs=logs or {})


def _tx(pid, at, status="EXECUTED"):
    return {"transactions": [{"teamId": 3, "status": status, "type": "FREEAGENT", "processDate": at,
                              "items": [{"type": "ADD", "playerId": 7, "toTeamId": 3},
                                        {"type": "DROP", "playerId": pid, "fromTeamId": 3}]}]}


def test_espn_drop_on_ryfts_advice_is_left_alone(tmp_path, monkeypatch):
    fa = _fa()
    sd = {"mine": [{"id": 7}], "fas": [fa]}
    d = _run(tmp_path, monkeypatch, sd, raw=_tx(44, NOW - 3600000),
             plan={"done": [{"add": {"id": 7}, "drop": {"id": 44}}], "moves": []})
    assert d["44"]["ryft"] == 1 and fa.get("drp") == 1 and not fa.get("drp_why")
    assert STR.add_ok(fa) is False                      # so the game plan, streams and pickups skip him too
    assert sd["drops"] == [{"id": 44, "at": NOW - 3600000, "ryft": 1, "why": None}]
    # a pending (not executed) claim is not a drop
    fa2 = _fa()
    _run(tmp_path / "x", monkeypatch, {"mine": [], "fas": [fa2]}, raw=_tx(44, NOW, status="PENDING"))
    assert not fa2.get("drp")


def test_roster_diff_catches_a_drop_without_espn_transactions(tmp_path, monkeypatch):
    _run(tmp_path, monkeypatch, {"mine": [{"id": 44}, {"id": 7}], "fas": []})
    fa = _fa()
    _run(tmp_path, monkeypatch, {"mine": [{"id": 7}], "fas": [fa]}, now=NOW + 60000)
    assert fa.get("drp") == 1


def test_a_real_change_brings_him_back_with_the_reason(tmp_path, monkeypatch):
    _run(tmp_path, monkeypatch, {"mine": [{"id": 7}], "fas": [_fa()]}, raw=_tx(44, NOW - DAY))
    fa = _fa(ppu=1)                                     # up to PP1 since
    RD.mark({"fas": [fa]})
    assert not fa.get("drp") and fa["drp_why"] == "Up to PP1 since you dropped him."
    fa = _fa(ev="D1")
    RD.mark({"fas": [fa]})
    assert fa["drp_why"] == "Up to the top pair since your drop."


def test_more_ice_time_since_the_drop_counts_as_a_change(tmp_path, monkeypatch):
    at = NOW - 4 * DAY
    row = lambda t, sec: [t, 0, 0, 0, 0, 0, 0, 0, 0, sec]
    logs = {"44": [row(at - DAY, 15 * 60), row(at - 2 * DAY, 15 * 60), row(at - 3 * DAY, 15 * 60)]}
    _run(tmp_path, monkeypatch, {"mine": [], "fas": [_fa()]}, raw=_tx(44, at), logs=logs)
    RD.STATE["logs"] = {"44": [row(NOW - DAY, 18 * 60), row(NOW - 2 * DAY, 17 * 60)] + logs["44"]}
    fa = _fa()
    RD.mark({"fas": [fa]})
    assert fa["drp_why"] == "Playing 17.5 min a night since your drop."


def test_forgotten_after_two_weeks_and_when_back_on_your_roster(tmp_path, monkeypatch):
    _run(tmp_path, monkeypatch, {"mine": [], "fas": [_fa()]}, raw=_tx(44, NOW))
    fa = _fa()
    _run(tmp_path, monkeypatch, {"mine": [], "fas": [fa]}, now=NOW + 15 * DAY)
    assert not fa.get("drp")
    _run(tmp_path, monkeypatch, {"mine": [], "fas": [_fa()]}, raw=_tx(44, NOW))
    d = _run(tmp_path, monkeypatch, {"mine": [{"id": 44}], "fas": []})
    assert "44" not in d
