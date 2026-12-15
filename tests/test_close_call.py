"""A move names its runner-up when another add is within half a point (user, 2026-12-15)."""
import core as C


def _p(n, rec=1.0, ppu=0, ev="F2", grp="F"):
    return {"id": n, "n": n, "grp": grp, "rec": rec, "rgp": 6, "inj": "ACTIVE", "tm": "NYR", "pos": "C", "ppu": ppu,
            "ev": ev}


def _model(pool_vals):
    base = [{"g": "F", "v": [0.0] * 4, "ok": True, "bar": 0.0, "p": _p("Robert Thomas"), "ir": True}]
    pool = [{"g": "F", "v": v, "waiver": False, "p": p, "x": None} for p, v in pool_vals]

    M = C.Model(base, pool, 4, {})
    return M


DAYS = ["Mon 15", "Tue 16", "Wed 17", "Thu 18"]


def test_names_close_runner_up_with_trade_off(monkeypatch):
    monkeypatch.setattr(C, "cost", lambda y, x, f: 0.0)
    M = _model([(_p("Arseni Silaev", rec=1.0), [1.0, 0, 1.0, 1.0]),
                (_p("Bobby Brink", rec=2.0, ppu=1), [1.45, 0, 1.45, 0])])
    cc = C.close_call(M, [(0, 0, 0)], (0, 0, 0), DAYS, 4)
    assert cc["n"] == "Brink"
    assert cc["txt"] == ", hotter and on PP1, but no Thursday game."


def test_quiet_when_runner_up_is_far_behind(monkeypatch):
    monkeypatch.setattr(C, "cost", lambda y, x, f: 0.0)
    M = _model([(_p("A B"), [1.0, 1.0, 1.0, 1.0]), (_p("C D"), [1.0, 0, 1.0, 0])])
    assert C.close_call(M, [(0, 0, 0)], (0, 0, 0), DAYS, 4) is None
