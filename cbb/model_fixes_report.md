# CBB model-improvement tests (2026-12-12) — exploratory, A0 unchanged

1. **Recency weighting (A3, cbb/a3.py, cbb/a3_report.md):** older games fade with a half-life. Chosen on 2022-25 only.
   Sides: no half-life helps (A0 best). Totals: 120-day half-life improves MAE by 0.015 (13.075 -> 13.060; 2026 13.729 -> 13.710) -- noise-level. **Dropped.**
2. **Availability (cbb/avail_probe.py, cbb/avail_test.py):** pregame proxy = share of a team's last-10-game minutes from players who played in its LAST game (23,830 games 2022-26 with closes).
   - Sides: explains model misses (+0.54 pts per 10% minutes-share edge, t 5.4); the close already prices part of it (close-model +0.33, t 16); residual vs close +0.32 (t 3.3).
   - Totals: no effect (t 1.5 vs model, 0.6 vs close).
   - A4 sides = A0 + availability term fit on 2022-25: MAE 2026 9.074 -> 9.052 (close 8.941). Edge >= 3 vs CBBD close 2026: 53.1% (+1.4% at -110); 2022-25 49.2%. **Real but small; does not beat the close.**
3. **Home bias found:** A0 sides overrate the home side by ~0.53 pts (t -7, 2022-25; holds in 2026). Correcting it alone: 2026 edge >= 2 vs close 52.4%.
Conclusion: model accuracy gains are marginal; the market is ~0.1 pts/game MAE better on sides and the gap is not closable with these inputs. The edge evidence remains timing/selection on totals (cbb/timing_test_report.md). Sides stay off.

## 2026-12-15: angle tests (cbb/angles_test.py, cbb/angles_report.md) — sources: Boyd's Bets CBB guide, r/HoopsAnalyticsU post
- **Altitude home teams (17 schools, 4,000+ ft):** the market prices it (home ATS 50.0-50.5%). A0 underrates them slightly relative to other home teams (residual -0.23 vs -0.68), CI wide. Not pursued.
- **Road dogs of 12-17:** 53.0% vs close 2022-26 (1,355-1,201), 51.3% 2014-21, 52.0% this season. A0 does not capture it (when A0 agrees with the dog: 51.5%). Thin, market-level; flag only.
- **Rest, sides:** no effect vs the close (market prices it).
- **Rest, totals (back-to-back = either team played the previous day):** A0 overshoots by ~2 pts relative to rested games in BOTH eras (2015-21: -0.89 vs +1.00; 2022-26: -1.34 vs +0.75). With a -2.0 adjustment, back-to-back totals edge >= 4 vs CBBD close: **2015-21 346-255 (57.6%, out of sample)**, 2022-26 161-138 (53.8%). Unadjusted 54.2% / 50.0%. **Strongest model fix found so far.**
- Registered for paper logging from 2026-12-15 (cbb/candidates.py -> cbb/state/candidates.csv): A5_total (back-to-back -2.0), A6_margin (home bias -0.53), flags for big home favorites and altitude. Promotion only through the A/B/C replacement rule on prospective data.
