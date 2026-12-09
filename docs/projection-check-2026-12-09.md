# Projection check (2026-12-09)

**Question:** how close is the app's per-game projection to what skaters actually scored? (User, 2026-12-09: "yes do
both" — merge the search polish, then check projections.)

**Data:** this season's ESPN per-game fantasy points (this league's scoring) for the 700 most-owned players, saved by
the manual "Projection check data" workflow (`tools/proj_fetch.py`, read-only) to the `proj-data` branch, plus NHL
standings as they stood each Monday. 570 skaters, 12,219 games, 9 weeks. For each week the projection is rebuilt from
only the games before that Monday, exactly as the app builds it, and compared with that week's real points
(`tools/proj_check.py`).

**Limit:** ESPN's season projection inside the outlook is today's, so it knows a little about the future; anything
that leans harder on it looks a bit better here than it would live.

## Findings
| | Result | Action |
|---|---|---|
| Overall | Bias +0.02 pts/game: well calibrated, including the free-agent tiers (0-50% owned within ±0.03) | none |
| Luck adjustment (shooting %) | Removing it is clearly worse | keep |
| Recent-form weight 0.20 | 0-0.1 tests ~0.3% better, but the leaky ESPN projection flatters "less form" | keep (Dec 6 change holds) |
| ESPN projection weight | More weight looks slightly better, but that is the leak | keep |
| **Opponent factor** | **Made predictions worse than no factor at all** (+0.4% error). Early-season standings are mostly noise, so a team that started 5-1 got treated as elite. Factor at full strength is right only once standings are pulled toward .500 by games played | **fixed: `streams.STAND_PRIOR = 30`** |
| Home ice | home 1.023 vs away 0.999: matches the app's ±2% | keep |
| Back-to-back (2nd night) | 0.97 vs 1.02, but no help once the opponent factor is in | no change |
| Spread | Top projections run high (2.5+/g: -0.23), low ones run low (<1/g: +0.15); shrinking 10% toward the F/D average is better in 8 of 9 weeks | **not changed yet**: it would shrink every move's gain ~10%, so the move bars (SHOW_NET etc.) must be re-checked with it. Revisit with the move backtest. |

**Opponent fix, tested:** with standings pulled toward .500 by 30 games, per-game error goes from +0.0078 (raw
factor, worse than none) to -0.0024 (better than none), beating the raw factor in 6 of 9 weeks; full strength is now
the right scale (x0.75-x1.0 best). Right now (about 28 games in) that roughly halves how much the matchup moves a
player's value; it grows toward the full ±15% as the season goes on. The real Nov 20 week replays to the same three
moves (nets within 0.1). Weak/strong opponent tags now need a truly weak/strong team.

Tests: `tests/test_steady_standings.py`.
