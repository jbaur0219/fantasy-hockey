"""Simulated weeks for core.NEXT_W (docs/next-week-credit-2026-12-08.md): plan the last days of a matchup with and
without next-week credit, then plan next week with a full set of moves; score this week's rest + next week.

  python tools/sim_next_week.py 300 0,0.15 4,5,6      # trials, weights, first day of the plan (4 = Fri)
  SEED=5000 SHIFT=0 python tools/sim_next_week.py ...  # other seeds; SHIFT=0 keeps next week in the long-term cost
"""
import os
import random
import sys
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import core as C            # noqa: E402
import longterm as LT       # noqa: E402

INF = float("inf")
NT = 32
DAYP = [0.35, 0.65, 0.35, 0.65, 0.40, 0.70, 0.45]


def schedule(rnd, ndays=35):
    out = {}
    for t in range(NT):
        g, prev = [], False
        for d in range(ndays):
            p = DAYP[d % 7] * (0.35 if prev else 1.0)
            prev = rnd.random() < p
            g.append(1 if prev else 0)
        out[t] = g
    return out


def player(pid, grp, pg, tm):
    return {"id": pid, "n": f"P {pid}", "grp": grp, "pos": "C" if grp == "F" else grp, "tm": tm, "out": pg, "ppg": pg,
            "rec": pg, "gp": 20, "inj": "ACTIVE", "slot": "C", "rl": None, "ev": None, "ppu": 0, "own": 30}


def vals(p, sch, mult, d0, n):
    return [round(p["out"] * mult[p["id"]][d] * sch[p["tm"]][d], 3) for d in range(d0, d0 + n)]


def lineup(rows, sch, mult, d0, n):
    tot = 0.0
    for d in range(d0, d0 + n):
        F = [p["out"] * mult[p["id"]][d] * sch[p["tm"]][d] for p in rows if p["grp"] == "F"]
        Dn = [p["out"] * mult[p["id"]][d] * sch[p["tm"]][d] for p in rows if p["grp"] == "D"]
        tot += C.day_value(F, Dn, [])
    return tot


def plan(roster, fas, sch, mult, d0, wk_end, moves, w, ok_fn):
    """Plan for days d0..wk_end-1 with next week [wk_end, wk_end+7) credited at weight w."""
    n = wk_end - d0
    import os
    fut0 = wk_end + (7 if w > 0 and os.environ.get("SHIFT", "1") == "1" else 0)          # long-term cost horizon starts after the credited tail

    def fg(p):
        return sum(sch[p["tm"]][d] for d in range(fut0, fut0 + 21))

    entries, base = [], []
    for p in roster:
        v = vals(p, sch, mult, d0, n)
        e = {"p": p, "v": v, "grp": p["grp"], "join": 0, "leave": INF}
        entries.append(e)
        ok = ok_fn(p)
        b = {"g": p["grp"], "v": v, "ok": ok, "bar": 1.0, "p": p, "e": e}
        if w > 0:
            b["vt"] = vals(p, sch, mult, wk_end, 7)
        base.append(b)
    pool = []
    cand = sorted(fas, key=lambda p: -sum(vals(p, sch, mult, d0, n)))[:30]
    for p in cand:
        v = vals(p, sch, mult, d0, n)
        x = {"p": p, "v": v, "grp": p["grp"], "waiver": False}
        r = {"g": p["grp"], "v": v, "waiver": False, "p": p, "x": x}
        if w > 0:
            r["vt"] = vals(p, sch, mult, wk_end, 7)
        pool.append(r)

    def cost(y, x, _fut):
        gap = y["out"] * fg(y) - max(x["out"], 1.45) * fg(x)
        return max(0.0, gap) * (LT.FIX_SHARE + (1 - LT.FIX_SHARE) * 0.2)

    days = [f"d{d}" for d in range(d0, wk_end)]
    old = C.NEXT_W
    C.NEXT_W = w
    try:
        with mock.patch.object(C, "build_inputs", return_value=(entries, base, pool)), \
                mock.patch.object(C, "cost", side_effect=cost), \
                mock.patch.object(LT, "assess", return_value=None):
            res = C.plan([], [], None, n, days, {}, {}, moves, {}, reasons=False)
    finally:
        C.NEXT_W = old
    return res


def apply(roster, fas, res):
    byid = {p["id"]: p for p in roster + fas}
    r, f = list(roster), list(fas)
    for mv in res["moves"]:
        a, d = byid[mv["add"]["id"]], byid[mv["drop"]["id"]]
        r = [p for p in r if p["id"] != d["id"]] + [a]
        f = [p for p in f if p["id"] != a["id"]] + [d]
    return r, f


def trial(seed, w, d0):
    rnd = random.Random(seed)
    sch = schedule(rnd)
    roster, fas, pid = [], [], 1
    for grp, k, mu in (("F", 12, 2.0), ("D", 7, 1.8)):
        for _ in range(k):
            roster.append(player(pid, grp, max(0.8, rnd.gauss(mu, 0.45)), rnd.randrange(NT)))
            pid += 1
    for grp, k, mu in (("F", 45, 1.35), ("D", 25, 1.3)):
        for _ in range(k):
            fas.append(player(pid, grp, max(0.4, rnd.gauss(mu, 0.35)), rnd.randrange(NT)))
            pid += 1
    mult = {p["id"]: [rnd.uniform(0.85, 1.15) for _ in range(35)] for p in roster + fas}
    moves = rnd.choice([1, 2, 3, 4]) if d0 >= 4 else rnd.choice([3, 5, 7])
    okf = lambda p: p["out"] < 1.9           # noqa: E731  (protected: producers)
    r1 = plan(roster, fas, sch, mult, d0, 7, moves, w, okf)
    ro, fa = apply(roster, fas, r1)
    wk1 = lineup(ro, sch, mult, d0, 7 - d0)
    r2 = plan(ro, fa, sch, mult, 7, 14, 7, 0.0, okf)       # next week: today's app, a full set of moves
    ro2, _ = apply(ro, fa, r2)
    wk2 = r2["total"]
    later = lineup(ro2, sch, mult, 14, 21)
    return wk1, wk2, later, len(r1["moves"]), sum(m.get("nxt", 0) for m in r1["moves"])


if __name__ == "__main__":
    N = int(sys.argv[1]) if len(sys.argv) > 1 else 60
    ws = [float(x) for x in sys.argv[2].split(",")] if len(sys.argv) > 2 else [0.0, 0.5, 1.0]
    d0s = [int(x) for x in sys.argv[3].split(",")] if len(sys.argv) > 3 else [4, 5, 6]
    C.TIME_BUDGET = 8.0
    res = {w: [] for w in ws}
    for i in range(N):
        d0 = d0s[i % len(d0s)]
        for w in ws:
            res[w].append(trial(int(os.environ.get("SEED", "1000")) + i, w, d0))
    b = res[ws[0]]
    for w in ws:
        r = res[w]
        two = [a[0] + a[1] - (x[0] + x[1]) for a, x in zip(r, b)]
        lat = [a[2] - x[2] for a, x in zip(r, b)]
        wk1 = [a[0] - x[0] for a, x in zip(r, b)]
        print(f"w={w}: this week {sum(wk1)/N:+.2f}  this+next {sum(two)/N:+.2f} (better {sum(t>0.05 for t in two)}, "
              f"worse {sum(t<-0.05 for t in two)}, worst {min(two):+.1f})  weeks 3-5 lineup {sum(lat)/N:+.2f}  "
              f"moves/wk {sum(a[3] for a in r)/N:.2f}")
