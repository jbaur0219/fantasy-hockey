#!/usr/bin/env python3
"""Back-to-back goalie check (offline, back end only). From proj_data.json.gz (the "Projection check data" workflow),
finds who started every team game this season and asks: how often does a goalie start, by his share of his team's
starts so far, on ordinary games vs each night of a back-to-back? Then scores the app's start chance with and without
dashboard.b2b_start (Brier score: lower is better), on the second half of the season.

  python tools/goalie_b2b_check.py proj_data.json.gz
"""
import gzip
import json
import sys
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import analyze as A    # noqa: E402
import dashboard as D  # noqa: E402
import gamelog         # noqa: E402

ET = timezone(timedelta(hours=-5))


def rows(path):
    d = json.load(gzip.open(path, "rt"))
    season = d["season"]
    gi, _, _ = gamelog.game_index(d["schedules"])
    starts = {}
    for pl in d["players"]:
        if A.POS.get(pl.get("defaultPositionId")) != "G":
            continue
        for s in pl.get("stats") or []:
            st = s.get("stats") or {}
            if s.get("statSplitTypeId") == 5 and s.get("seasonId") in (None, season) and float(st.get("0") or 0) >= 1:
                gid = str(s.get("externalId") or "")
                if gid in gi:
                    starts[(s.get("proTeamId") or pl.get("proTeamId"), gid)] = pl["id"]       # stat 0 = game started
    tg = defaultdict(list)
    for gid, (dt, h, a) in gi.items():
        tg[h].append((dt, gid))
        tg[a].append((dt, gid))
    out = []
    for tid, lst in tg.items():
        played = [(dt, gid) for dt, gid in sorted(lst) if (tid, gid) in starts]
        days = [datetime.fromtimestamp(dt / 1000, ET).date() for dt, _ in played]
        cnt = Counter()
        for k, (dt, gid) in enumerate(played):
            prev = k > 0 and (days[k] - days[k - 1]).days == 1
            nxt = k + 1 < len(played) and (days[k + 1] - days[k]).days == 1
            for g in set(cnt) | {starts[(tid, gid)]}:
                if k >= 8:
                    out.append({"k": k, "sh": cnt[g] / k, "prev": prev, "nxt": nxt, "st": starts[(tid, gid)] == g,
                                "first": prev and starts.get((tid, played[k - 1][1])) == g})
            cnt[starts[(tid, gid)]] += 1
    return out


def main(path):
    rs = rows(path)
    cl = lambda x: D.clamp(x, 0.15, 0.9)                                    # noqa: E731
    flat = lambda r: cl(r["sh"])                                            # noqa: E731
    b2b = lambda r: D.b2b_start(cl(r["sh"]), r["prev"])                     # noqa: E731
    known = lambda r: D.b2b_start(cl(r["sh"]), r["prev"], r["first"])       # noqa: E731
    brier = lambda xs, f: sum((f(r) - r["st"]) ** 2 for r in xs) / len(xs)  # noqa: E731
    mae = lambda xs, f: sum(abs(f(r) - r["st"]) for r in xs) / len(xs)      # noqa: E731
    out = [f"# Back-to-back goalie check ({len(rs)} goalie-games)", ""]
    both = [r for r in rs if r["prev"] and r["first"]]
    out.append(f"Started both nights: {sum(r['st'] for r in both)} of {len(both)}")
    for name, f in (("ordinary games", lambda r: not r["prev"] and not r["nxt"]),
                    ("first night", lambda r: r["nxt"] and not r["prev"]), ("second night", lambda r: r["prev"])):
        out.append(f"\n## {name}: share so far -> how often he started")
        for lo, hi in ((0, .25), (.25, .4), (.4, .6), (.6, .75), (.75, 1.01)):
            b = [r for r in rs if lo <= r["sh"] < hi and f(r)]
            if b:
                out.append(f"- {lo}-{hi}: {len(b)} games, started {sum(r['st'] for r in b) / len(b):.0%}")
    kmid = sorted(r["k"] for r in rs)[len(rs) // 2]
    te = [r for r in rs if r["k"] >= kmid]
    out.append("\n## Second half of the season (Brier, lower is better | average miss)")
    for name, xs in (("all games", te), ("second nights", [r for r in te if r["prev"]])):
        out.append(f"- {name} ({len(xs)}): before {brier(xs, flat):.3f} | {mae(xs, flat):.2f}; "
                   f"after {brier(xs, b2b):.3f} | {mae(xs, b2b):.2f}; "
                   f"after, first night's starter known {brier(xs, known):.3f} | {mae(xs, known):.2f}")
    txt = "\n".join(out)
    print(txt)
    return txt


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "proj_data.json.gz")
