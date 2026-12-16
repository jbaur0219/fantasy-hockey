"""Backtest: do free agents picked by projection score their projection? (FA_REAL in app.js, 2026-12-16)
Each Monday, F and D free agents ranked 1-5 and 6-9 by estimate vs rostered players: real pts per game played over the
next 4 weeks / estimate.  python tools/fa_real_check.py proj_data.json.gz   (proj-data branch; offline, read-only)
Result 2026-12-16 (7 weeks): FA top-5 0.77, FA ranks 6-9 0.81, rostered top-36 0.91, all rostered 1.01."""
import sys
from datetime import timedelta
sys.argv=['x',sys.argv[1]]
src=open('tools/stream_spot_check.py').read().split("res = defaultdict(list)")[0]
g={'__file__':'tools/stream_spot_check.py'};exec(compile(src,'s','exec'),g)
players,fa,teams,mons,est,day=g['players'],g['fa'],g['teams'],g['mons'],g['est'],g['day']
import statistics as S
def real(p,mon,n=28):
    end=mon+timedelta(days=n);pts=[x['pts'] for x in p['games'] if mon<=day(x['d'])<end]
    return (sum(pts),len(pts))
rows={'fa_rank6_9':[0,0,0],'fa_top5':[0,0,0],'rostered_top36':[0,0,0],'rostered_all':[0,0,0]}
rost=[p for R in teams for p in R]
for mon in mons[:-3]:
    e={p['id']:est(p,mon) for p in players}
    for grp in 'FD':
        f=sorted([p for p in fa if p['grp']==grp],key=lambda p:-e[p['id']])
        for lab,sel in (('fa_top5',f[:5]),('fa_rank6_9',f[5:9])):
            for p in sel:
                s,n=real(p,mon);rows[lab][0]+=s;rows[lab][1]+=n;rows[lab][2]+=e[p['id']]*n
    rs=sorted(rost,key=lambda p:-e[p['id']])
    for lab,sel in (('rostered_top36',rs[:36]),('rostered_all',rs)):
        for p in sel:
            s,n=real(p,mon);rows[lab][0]+=s;rows[lab][1]+=n;rows[lab][2]+=e[p['id']]*n
for k,(s,n,ex) in rows.items(): print(f"{k:16s} games {n:5d}  est/g {ex/n:.2f}  real/g {s/n:.2f}  ratio {s/ex:.2f}")
