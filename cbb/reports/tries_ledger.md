# SAIF CBB tries ledger

Every model, adjustment, angle and policy tested for college basketball, in order, with the result that decided it.
Purpose (rule iii in the review of Szeder's guide): count the tries. With ~25 ideas tested, one or two
"winners" at the 5% level are expected by luck alone; a later pass must clear its own pre-registered test.

Status key: LIVE = running as the baseline / paper log; PAPER = logged prospectively as a candidate, no say in picks;
DROPPED = failed and stopped; PARKED = inconclusive or invalid as built, not running; FEED = January paper feed.
"vs close" = against the CBBD closing line, not a bettable price. "book prices" = logged FanDuel / DraftKings /
BetRivers quotes. Source docs: cbb/abc_report.md, cbb/shadow_review*.md, cbb/timing_test_report.md,
cbb/model_fixes_report.md, cbb/angles_report.md; Dec 15 screens supplied by the paper-tracker pipeline (chat record).

| # | Try | Registered / run | Data and test | Result that decided it | Status |
|---|---|---|---|---|---|
| 1 | A0 efficiency ratings, sides | Nov 2 backtest; frozen v1 Nov 6 | Walk-forward 2014-26; shadow at book prices from Nov 7 | Shadow Nov 7-Dec 22: 343-408, -13.5% (scoreboard) | LIVE baseline, sides off |
| 2 | A0 totals | same | same | Shadow Nov 7-Dec 22: 255-251, -4.2% | LIVE baseline |
| 3 | A1 calibration + uncertainty | Nov 6 | A/B/C dev 2017-24; shadow | Dev: no gain over A0; shadow no better (A1 sides 321-391) | PAPER (shadow log) |
| 4 | A2 roster-aware priors | Nov 6 | Dev 2017-24 | MAE 8.980 vs 8.987, no gain | DROPPED |
| 5 | C1 opener + shrunk model gap | Nov 6 | Shadow | Worst variant (sides 33-51, totals 69-78) | PAPER (shadow log) |
| 6 | Probability recalibration | Nov 6 | Fit Feb-Dec 2025, audit Jan-Apr 2026 | Log loss 0.6936 sides / 0.6928 totals vs coin flip 0.6931 | DROPPED (no staking-grade probabilities) |
| 7 | CBBD published ratings as an input | Dec 12 | 887 graded games Nov 19-Dec 10 | Avg miss 10.5 vs A0 9.7; adds nothing | DROPPED |
| 8 | Entry timing: 10 PM / 7 AM vs 10:15 | Pre-registered Dec 12 | 2025-26 historical Odds API, totals | 7 AM +3.8% (1,284 bets, CI -1.4 to +8.8); paired vs 10:15 only +0.1 pts | PAPER: live snapshots from Dec 13, decide at January review |
| 9 | Skip edges that appear only at 10:15 | Registered Dec 12 (exploratory finding) | Same; live from Dec 13 | Historical: 10:15-only bets -8.3%; not yet tested live | PAPER |
| 10 | A3 recency weighting | Dec 12 | Half-life grid on 2022-25, check 2026 | Sides: none helps; totals -0.015 MAE (noise) | DROPPED |
| 11 | A4 availability proxy (who played last game) | Dec 12 | 23,830 games 2022-26 | Sides MAE 9.074 -> 9.052 (2026); does not beat the close; totals no effect | PARKED |
| 12 | A6 home-bias correction (-0.53) | Found Dec 12 | 2022-25 fit, held 2026; book prices this season | This season sides 291-325 (-10.3%) vs A0 284-334 (-12.9%), still losing | PAPER (candidates.csv) |
| 13 | Altitude home court | Dec 15 | 2014-27 vs close | Home ATS 50.0-50.5%: priced in | DROPPED |
| 14 | Road dogs of 12-17 | Dec 15 | 2014-27 vs close | 2022-26 53.0% (1,355-1,201), 2014-21 51.3%; A0 does not help | PAPER flag only |
| 15 | Rest, sides | Dec 15 | 2014-26 vs close | No effect | DROPPED |
| 16 | A5 back-to-back totals -2 | Dec 15 | 2015-21 out of sample vs close; this season book prices | 2015-21 57.6% vs close; this season 15-18 (-13.1%) | PAPER (candidates.csv) |
| 17 | Market-anchored totals challenger (w=0.066) | Dec 15 screen | Nov 19-Dec 13, 725 games, 6:55 prices | 27-33; log loss +0.00018 vs market (practical lift ruled out) | DROPPED |
| 18 | Totals: market + pace | Dec 15 follow-on | same window | 41-64, ROI CI entirely below 0 | DROPPED |
| 19 | Totals: A0 + prior-season bias | Dec 15 follow-on | same | Worse than market (log loss CI excludes 0); bias flips by season | DROPPED |
| 20 | Totals: market + short rest | Dec 15 follow-on | same | Lift ruled out | DROPPED |
| 21 | ATS: line bands + venue | Dec 15 follow-on | same | 37-33, no lift | DROPPED |
| 22 | ATS: SAIF residual | Dec 15 follow-on | same | 47-33, lift CI includes 0, exact closing value negative | DROPPED (no advance) |
| 23 | ATS: rest difference (archive-delay proxy) | Dec 15 follow-on | same | 52-39; feature mixes rest with archive delay; closing value negative | PARKED (invalid as built) |
| 24 | ML: SAIF residual | Dec 15 follow-on | same | 31-26, lift CI includes 0 | DROPPED (no advance) |
| 25 | Shot-quality totals | Dec 15 | Dated ESPN archive, 714 games | 47-33 but log loss -0.000073 (bar 0.002) and closing value -1.07pp | DROPPED |
| 26 | Shot-quality ATS | Dec 15 | 717 games | 34-28; log loss -0.000244, failed the locked 0.002 bar | FEED: January paper feed, attribution withheld, no promotion |

Baselines (not tries): market-only ATS / totals / ML at 6:55 prices. Note: the market-only ATS record is unresolved
(36-28 +4.72u in the follow-on JSON, 728 paired games; 36-26 +6.72u in the tracker's Dec 15 reconciliation).
Do not rely on either until the filters are matched.

**Count:** 26 tries, 4 still paper candidates (#8, #9, #12, #16), 1 flag (#14), 1 January feed (#26). None has
passed a pre-registered prospective test yet. Add every new idea here before it is tested.
