# How top fantasy hockey players win, vs what the app does (2026-12-11)

Research only, no code changed. Asked by Jack: "I want this app trained on the best players and their nuances. If you think that is a good idea and something the app is lacking."

## Honest answer
- There is no dataset of "the best players' moves" to train on. Unlike fantasy football, I found no public accuracy leaderboard for fantasy hockey experts (FantasyPros publishes NHL consensus rankings, but its accuracy awards are for football and baseball). What does exist is a well-known playbook that DobberHockey, Daily Faceoff, Fantasy Hockey Roundtable / The Hockey News, ESPN and The Athletic all repeat.
- The app already follows most of that playbook, often more precisely than a person can. So this is worth a few targeted upgrades, not a rebuild.

## The playbook, and where the app stands
| What top players do | App today |
|---|---|
| Stream for games played: more games, and games on light nights (when fewer than half the teams play) when your lineup has open spots | Done. Every move is judged by the points of the best day-by-day lineup, so only games that fit count (core.py). |
| Only roster or add players with a real role: top six, top-four D, PP1 | Done. Daily Faceoff lines and PP units (roles.py); adds must have a top role (streams.add_ok). |
| Don't chase hot streaks; trust underlying numbers | Done, and tested on this season's data (form weight cut to 0.20, 2026-12-06). |
| Shooting luck regression (goals vs expected goals) | Done for goals: xG from MoneyPuck (enrich.py). |
| Assist / on-ice luck (IPP, on-ice shooting %, PDO) to find buy-low and sell-high players | Missing. Assists are most of a skater's points, and xG doesn't touch them. "Luck-adj" is only a number in the stats table. |
| Goalies: start the goalie whose team is likely to win; use betting lines | Done (odds.py, To do goalie calls). |
| Goalies: backups usually start one game of a back-to-back; stream backups on those nights | Missing. Start chance for later days is the season share for every game; back-to-backs aren't looked at (only planner.py shows them). |
| Jump on line / PP promotions before the league does | Partial. A promotion updates the player's value on the next build, but nothing alerts you that a free agent just moved up. |
| Opponent strength and schedule | Done (opponent and home-ice adjustment, Schedule edge). |
| Use the matchup state: protect a lead, swing for upside when behind | Done (SAFE_WIN for goalie adds, core.risk). |
| Late-week moves that also help next week | Done (PR 31). |
| Trades: sell high on luck, buy low on bad luck, consolidate 2-for-1 to open a streaming spot | Partial. Trade finder values rest-of-season projections (so it already leans buy-low), but doesn't flag luck, and an opened spot is valued as a typical free agent, not as a streaming spot. |
| Playoff schedule planning (games in playoff weeks), trades before the deadline | Done (playoffs.py), shown from Feb 1 by Jack's rule. |
| Categories punting, keeper/dynasty, weekly lineups | Other threads are building these. |
| Draft prep: light-day tie-breaks, goalie strategy, value vs ADP | Missing (on the readiness list as "draft assistant"); not urgent until fall 2027. |

## Ranked improvements (recommended)
1. **Back-to-back goalie starts.** Lower the starter's start chance on the second night of a back-to-back and raise the backup's; flag backups starting those nights against weak teams as goalie streams. Fixes the goalie calls for later days, which are the riskiest moves the app makes (worst week-1 miss was a goalie swap). Check with accuracy.py data before turning on.
2. **Assist luck (on-ice shooting %, PDO, IPP) in the projection.** Extend the luck adjustment from goals to assists. Only keep it if the backtest says it predicts better, like the hot-streak test did.
3. **Buy-low / sell-high in the Trade finder.** Once #2 exists: tag "Sell high" on your players running on luck and "Buy low" on rivals' players, inside the existing deal cards (no new screen).
4. **Promotion alert.** One push when a free agent moves up to a top line or PP1 and the plan wants him, so you get him before your league does.
5. **Later: draft assistant** for next season, and valuing a 2-for-1's open spot as a streaming spot.

## Sources
- DobberHockey, buy low / sell high with IPP: https://dobberhockey.com/hockey-home/eastern-edge/buylowipp
- DobberHockey, PDO for fantasy value: https://dobberhockey.com/?p=79989
- Daily Faceoff, goalies and back-to-backs: https://www.dailyfaceoff.com/news/fantasy-hockey-targeting-goalies-with-back-to-back-games
- Daily Faceoff, light days: https://www.dailyfaceoff.com/news/fantasy-hockey-using-light-days-to-your-advantage-on-draft-day
- ESPN, add / drop / stream: https://africa.espn.com/fhl/story/_/id/35196481/espn-nhl-how-add-drop-stream-max-your-team
- The Hockey News (Fantasy Hockey Roundtable), buy-low by shooting %: https://thehockeynews.com/nhl/fantasy/latest-news/matthew-tkachuk-and-other-buy-low-candidates-based-on-shooting-percentages
