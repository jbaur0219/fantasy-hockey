"""Spread vs move bars (offline, back end only): if skater values are pulled toward the F/D middle, which add/drop
moves change sides of the bar, and did those moves actually help? Replays this season on real ESPN game logs.

  python tools/spread_bars.py proj_data.json.gz [k]     (k = how much spread is kept; 0.9 = the app)

Pools are by projection rank at that Monday (drops: forwards 80-130 / defense 40-65, adds: the next 170 / 85), never
by ownership: today's ownership knows who got hot later and made moves look 0.9 pts worse than they were."""
import gzip, json, math, random, sys
from collections import defaultdict
ROOT = __import__("pathlib").Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))
import proj_check as PC
import streams as STR

path = sys.argv[1]
K = float(sys.argv[2]) if len(sys.argv) > 2 else 0.9
players, abbr = PC.load(path)
with gzip.open(path, "rt") as f:
    PC.STANDINGS.update(json.load(f).get("standings") or {})
gv = PC.goal_value(players)
rs = PC.rows(players, gv)

# per-game projection with the app's opponent factor
for r in rs:
    st = PC.stand_at(r["t0"])
    r["gm"] = [STR._mult(abbr.get(g["tm"], "?"), abbr.get(g["opp"], "?"), g["home"], st)[0] for g in r["wk"]]
# F/D average of projections, per week (point in time, what the app could know)
mu = {}
for t0 in {r["t0"] for r in rs}:
    for grp in "FD":
        b = [r for r in rs if r["t0"] == t0 and r["grp"] == grp]
        mu[(t0, grp)] = sum(r["proj"] * r["n"] for r in b) / sum(r["n"] for r in b)

def week_pts(r, k):
    m = mu[(r["t0"], r["grp"])]
    p = m + k * (r["proj"] - m)
    return sum(p * x for x in r["gm"])

pairs = []
for t0 in sorted({r["t0"] for r in rs}):
    for grp in "FD":
        wk = [r for r in rs if r["t0"] == t0 and r["grp"] == grp]
        rk = sorted(wk, key=lambda r: -r["proj"])         # point-in-time rank only (today's ownership would leak)
        cut, lo_ = (130, 80) if grp == "F" else (65, 40)
        drops = rk[lo_:cut]                                 # bottom of a typical roster
        adds = rk[cut:cut + 170 if grp == "F" else cut + 85]
        for a in adds:
            ea, ea2, aa = week_pts(a, 1.0), week_pts(a, K), sum(g["pts"] for g in a["wk"])
            for d in drops:
                e = ea - week_pts(d, 1.0)
                if e < 0:
                    continue
                pairs.append({"t0": t0, "a": a["p"]["id"], "d": d["p"]["id"], "E": e, "Es": ea2 - week_pts(d, K),
                              "A": aa - sum(g["pts"] for g in d["wk"]), "dn": a["n"] - d["n"]})

print(f"{len(players)} skaters, {len(pairs)} candidate add/drop pairs over {len({p['t0'] for p in pairs})} weeks, k={K}")

def slope(ps, key):
    n = len(ps); mx = sum(p[key] for p in ps) / n; my = sum(p["A"] for p in ps) / n
    return sum((p[key] - mx) * (p["A"] - my) for p in ps) / sum((p[key] - mx) ** 2 for p in ps)

pos = [p for p in pairs if p["E"] >= 0.5]
print(f"actual vs expected slope (1.0 = calibrated), moves with E>=0.5:  today {slope(pos,'E'):.2f}   shrunk {slope(pos,'Es'):.2f}")

def summ(ps, label):
    if not ps:
        print(f"{label}: none"); return
    wk = defaultdict(list)
    for p in ps: wk[p["t0"]].append(p["A"])
    wmeans = [sum(v) / len(v) for v in wk.values()]
    # cluster bootstrap by week
    random.seed(1); bs = []
    keys = list(wk)
    for _ in range(2000):
        s = [x for k in (random.choice(keys) for _ in keys) for x in wk[k]]
        bs.append(sum(s) / len(s))
    bs.sort()
    pe = sum(p["E"] for p in ps) / len(ps); pes = sum(p["Es"] for p in ps) / len(ps)
    act = sum(p["A"] for p in ps) / len(ps)
    up = sum(1 for p in ps if p["A"] > 0) / len(ps)
    print(f"{label}: n={len(ps)}  expected today {pe:.2f} / shrunk {pes:.2f}  actual {act:+.2f} "
          f"(90% {bs[100]:+.2f}..{bs[1900]:+.2f})  ahead {up:.0%}  weeks positive {sum(m>0 for m in wmeans)}/{len(wmeans)}")

print("\n## Bands by today's expected gain")
for lo, hi in ((0.5, 1.0), (1.0, 1.5), (1.5, 2.0), (2.0, 3.0), (3.0, 99)):
    summ([p for p in pairs if lo <= p["E"] < hi], f"E {lo}-{hi}")
print("\n## Bands by shrunk expected gain")
for lo, hi in ((0.5, 1.0), (1.0, 1.5), (1.5, 2.0), (2.0, 3.0), (3.0, 99)):
    summ([p for p in pairs if lo <= p["Es"] < hi], f"Es {lo}-{hi}")
for bar in (1.0, 0.5):
    print(f"\n## Bar {bar}")
    summ([p for p in pairs if p["E"] >= bar and p["Es"] < bar], "falls off with shrink")
    summ([p for p in pairs if p["E"] < bar and p["Es"] >= bar], "joins with shrink")
    summ([p for p in pairs if p["E"] >= bar and p["Es"] >= bar], "clears both")
    for b in (0.75, 0.8, 0.85, 0.9, 1.0) if bar == 1.0 else (0.4, 0.45, 0.5):
        summ([p for p in pairs if b <= p["Es"] < b + 0.25], f"shrunk just over {b}")
# Top pick per week per drop: does shrink change the best add for a given drop?
best = defaultdict(lambda: [None, None])
for p in pairs:
    k = (p["t0"], p["d"])
    if best[k][0] is None or p["E"] > best[k][0]["E"]: best[k][0] = p
    if best[k][1] is None or p["Es"] > best[k][1]["Es"]: best[k][1] = p
same = sum(1 for a, b in best.values() if a["a"] == b["a"])
diff = [(a, b) for a, b in best.values() if a["a"] != b["a"]]
print(f"\n## Best add for each drop: same pick {same}/{len(best)}")
if diff:
    print(f"when it differs: today's pick actual {sum(a['A'] for a,b in diff)/len(diff):+.2f}, "
          f"shrunk pick actual {sum(b['A'] for a,b in diff)/len(diff):+.2f}  (n={len(diff)}, "
          f"shrunk pick has more games in {sum(b['dn']>a['dn'] for a,b in diff)})")
