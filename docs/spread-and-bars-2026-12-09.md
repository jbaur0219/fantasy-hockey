# Spread fix vs the move bars (2026-12-09)

**Question:** the projection check (`docs/projection-check-2026-12-09.md`) found skater projections a bit too spread out
(stars ~0.2/g high, low ones ~0.15/g low) and that pulling them 10% toward the F/D middle predicts better in 8 of 9
weeks. It was held back because it might shrink every move's gain and push good moves under the bars (SHOW_NET 1.0,
LATE_NET 0.5). Do the bars still hold with it?

**Data:** the same 12,219 real skater games (`proj-data` branch). For each of 9 weeks, every add/drop pair the plan
could make: drops = the bottom of a typical roster by projection that Monday (forwards ranked 80-130, defense 40-65),
adds = the next tier down (free-agent level), same position group. 16,355 pairs. Expected gain = projected points
(with the app's opponent factor) over the games each played that week; actual = real points added minus points given
up. Tool: `tools/spread_bars.py`.

The user's own logged moves could not be used: the live log is on the Railway volume (not reachable from the cloud
session) and the repo copy stops at Nov 22 with 5 scored moves, far under the backtest's 15-move minimum.

## Findings
| | Result |
|---|---|
| Does it shrink move gains? | **No.** Moves near the bar went *up* ~0.05-0.1, not down 10%. The moves the plan makes are between two below-average players, so both get pulled up; the gap from talent shrinks a little and the gap from extra games grows a little. |
| Moves that fall under 1.0 (or 0.5) | **None.** |
| Moves that newly clear 1.0 | 672, mostly "more games" moves. Actual **+1.24** pts (90% range +0.86..+1.63), ahead 67%, positive in 9 of 9 weeks: good moves. |
| Moves that newly clear 0.5 (late week) | 1,122. Actual +0.58 (+0.19..+0.99). Fine for the late bar. |
| Moves just over 1.0 with the fix | Actual +1.17: the bar still means about what it says. |
| Best add for each drop | Same player in 572 of 572 cases. |
| Real Nov 20 week (full build replay) | Same three moves, same days; gains 0.04-0.09 lower each. |

**Decision:** bars unchanged. Ship the fix (`streams.SPREAD = 0.9`, middle F 1.44 / D 1.54, applied in `eff_out`).
Drop protection (STAR_OUT, producing) reads the raw outlook, so no star loses protection. Rankings keep their order.

**A trap found on the way:** picking pools by today's ESPN ownership made every move look ~0.9 pts worse than it was
(players rostered today are partly the ones who got hot later). Any future backtest on this data must pick pools by
point-in-time projection, never today's ownership.

Tests: `tests/test_spread.py`.
