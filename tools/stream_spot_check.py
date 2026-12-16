"""Backtest: what is one extra open roster spot worth per week, with real past points?
Fake 12-team league drafted by ESPN ownership (13 F + 7 D each), weekly re-estimates from games before Monday.
Used for the trade lab's bench and open-spot values (app.js rosterExtra).
  python tools/stream_spot_check.py proj_data.json.gz   (proj-data branch; offline, read-only)"""
import sys, gzip, json, statistics as stt
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent; sys.path.insert(0, str(ROOT)); sys.path.insert(0, str(ROOT / 'tools'))
import proj_check as PC
ET = timezone(timedelta(hours=-5))
players, abbr = PC.load(sys.argv[1])
def day(ms): return datetime.fromtimestamp(ms/1000, ET).date()
team_days = defaultdict(set)
for p in players:
    p['by'] = {}
    for g in p['games']:
        d = day(g['d']); p['by'][d] = g; team_days[g['tm']].add(d)
def team_on(p, d):
    t = None
    for g in p['games']:
        if day(g['d']) <= d: t = g['tm']
        else: break
    return t if t is not None else p['games'][0]['tm']
def plays(p, d): return d in team_days[team_on(p, d)]
def actual(p, d): g = p['by'].get(d); return g['pts'] if g else 0.0
def est(p, mon):
    pr = [g['pts'] for g in p['games'] if day(g['d']) < mon]
    pj = p['pj'] if p['pj'] is not None else 1.3
    return (sum(pr) + 10*pj) / (len(pr) + 10)
SL = {'F': 9, 'D': 5, 'U': 1}
def day_lineup(ps, d, e):
    """best lineup from players with a game today by estimate; returns (actual pts, open F, open D, open U)"""
    a = [p for p in ps if plays(p, d)]
    F = sorted([p for p in a if p['grp']=='F'], key=lambda p: -e[p['id']])
    Dd = sorted([p for p in a if p['grp']=='D'], key=lambda p: -e[p['id']])
    used = F[:9] + Dd[:5]; rest = sorted(F[9:]+Dd[5:], key=lambda p: -e[p['id']])
    if rest: used.append(rest[0])
    return sum(actual(p, d) for p in used), max(0, 9-len(F)), max(0, 5-len(Dd)), 0 if rest else 1, used
ranked = sorted(players, key=lambda p: -(p['own'] or 0))
F_ = [p for p in ranked if p['grp']=='F']; D_ = [p for p in ranked if p['grp']=='D']
NT = 12; teams = [[] for _ in range(NT)]
def snake(pool, k):
    i = 0
    for r in range(k):
        order = range(NT) if r % 2 == 0 else range(NT-1, -1, -1)
        for t in order: teams[t].append(pool[i]); i += 1
    return i
nf = snake(F_, 13); nd = snake(D_, 7)
fa = F_[nf:] + D_[nd:]
mons = sorted({d - timedelta(days=d.weekday()) for t in team_days.values() for d in t})
mons = [m for m in mons if m >= datetime(2026,10,19).date() and m + timedelta(days=6) <= max(max(t) for t in team_days.values())]
res = defaultdict(list); games = defaultdict(list); spg = defaultdict(list)
for mon in mons:
    days = [mon + timedelta(days=i) for i in range(7)]
    e = {p['id']: est(p, mon) for p in players}
    fa_s = sorted(fa, key=lambda p: -e[p['id']])
    ngm = lambda p: sum(plays(p, d) for d in days)
    for ti, R in enumerate(teams):
        base = sum(day_lineup(R, d, e)[0] for d in days)
        # static: typical free agent held all week (ranks 6-9 by weekly value, like repFA): take rank 7
        wk = sorted(fa, key=lambda p: -e[p['id']]*ngm(p))
        for lab, pick in (('static_best', wk[0]), ('static_typical', wk[6])):
            res[lab].append(sum(day_lineup(R+[pick], d, e)[0] for d in days) - base)
        # streaming with m pickups this week: greedy, hold a streamer; when he has no game (or no open slot for him)
        # and moves remain, pick the FA with a game today and the most estimated points over the rest of the week
        for m in (1, 2, 3, 4, 7):
            cur = None; used = 0; pts = 0.0; gfill = 0; taken = set()
            for i, d in enumerate(days):
                _, oF, oD, oU, _ = day_lineup(R, d, e)
                def fits(p): return plays(p, d) and ((oF or oU) if p['grp']=='F' else (oD or oU))
                if (cur is None or not fits(cur)) and used < m:
                    def score(p):
                        rest = days[i:]; g = 0
                        for dd in rest:
                            if not plays(p, dd): continue
                            _, a, b, c, _ = day_lineup(R, dd, e)
                            g += 1 if ((a or c) if p['grp']=='F' else (b or c)) else 0
                        return e[p['id']]*g
                    cand = [p for p in fa_s[:120] if p['id'] not in taken and fits(p)]
                    if cand:
                        cur = max(cand, key=score); used += 1; taken.add(cur['id'])
                if cur is not None and fits(cur):
                    pts += actual(cur, d); gfill += 1
            res[f'stream_m{m}'].append(pts); games[m].append(gfill)
            if gfill: spg[m].append(pts/gfill)
out = [f'{len(mons)} weeks x {NT} teams = {len(res["static_best"])} team-weeks']
for k, v in res.items():
    out.append(f'{k:16s} mean {stt.mean(v):5.2f} pts/wk  median {stt.median(v):5.2f}')
for m in games:
    out.append(f'm={m}: streamer games filled/wk {stt.mean(games[m]):.2f}, actual pts per filled game {stt.mean(spg[m]):.2f}')
# open slot counts per day for reference
oc = []
for mon in mons:
    e = {p['id']: est(p, mon) for p in players}
    for R in teams:
        for i in range(7):
            d = mon + timedelta(days=i); _, a, b, c, _ = day_lineup(R, d, e)
            if any(d in s for s in team_days.values()): oc.append(a+b+c)
out.append(f'open skater slots per game day: mean {stt.mean(oc):.2f}, share of game days with 1+ open {sum(1 for x in oc if x)/len(oc):.2f}')
print('\n'.join(out))
# app's current model: weekly value = est x games, best 9F/5D/1U by weekly value; gain from a typical FA (rank 6-9)
import statistics as S2
def wl(ps, e, ng):
    F = sorted([e[p['id']]*ng(p) for p in ps if p['grp']=='F'], reverse=True)
    Dd = sorted([e[p['id']]*ng(p) for p in ps if p['grp']=='D'], reverse=True)
    rest = sorted(F[9:]+Dd[5:], reverse=True)
    return sum(F[:9])+sum(Dd[:5])+(rest[0] if rest else 0)
gains=[]; fapg=[]; fag=[]
for mon in mons:
    days=[mon+timedelta(days=i) for i in range(7)]
    e={p['id']:est(p,mon) for p in players}; ng=lambda p: sum(plays(p,d) for d in days)
    wk=sorted(fa,key=lambda p:-e[p['id']]*ng(p)); reps=wk[5:9]
    for R in teams:
        b=wl(R,e,ng); gains.append(S2.mean(max(0,wl(R+[r],e,ng)-b) for r in reps))
    fapg += [e[r['id']] for r in reps]; fag += [ng(r) for r in reps]
    top = sorted(fa_s[:120] if False else fa, key=lambda p:-e[p['id']])[:30]
print(f'app model credit for the open spot (typical FA): {S2.mean(gains):.2f} pts/wk; typical FA est ppg {S2.mean(fapg):.2f}, games {S2.mean(fag):.2f}')
# projected streamer ppg: est of streamers actually picked isn't stored; approximate with top-30 FA est
# share of each roster rank's games (by weekly value) that make the daily lineup: the bench skaters' BENCH_FIT
fit = defaultdict(lambda: [0, 0])
for mon in mons:
    days = [mon + timedelta(days=i) for i in range(7)]; e = {p['id']: est(p, mon) for p in players}
    ng = lambda p: sum(plays(p, d) for d in days)
    for R in teams:
        wv = sorted(R, key=lambda p: -e[p['id']]*ng(p))
        for d in days:
            uid = {p['id'] for p in day_lineup(R, d, e)[4]}
            for r, p in enumerate(wv):
                if plays(p, d): fit[r][1] += 1; fit[r][0] += p['id'] in uid
print('games in the lineup by roster rank: ' + ', '.join(f'{r+1}: {a/b:.2f}' for r, (a, b) in sorted(fit.items())))
