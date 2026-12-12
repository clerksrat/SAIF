# SAIF CBB: Entry-Timing Test, Pre-Registration

Registered 2026-12-12, before any historical odds were pulled (git timestamp of this file is the proof).
Trigger: Jeff bought The Odds API START 20K ($30/mo) on 2026-12-12. Paid plans include historical odds.

## Question
Our model's totals edge shows up as line movement (morning to pre-tip +0.3 to +0.4 pts per book; untimed
opener to pre-tip ~+0.6), but at the 10:15 ET morning price totals are about break-even (shadow test through
Dec 11: A0 211-199, -2.2%). Does entering EARLIER capture enough of that move to make totals profitable at
real prices?

## Data
- The Odds API historical NCAAB totals, FanDuel / DraftKings / BetRivers, 2025-26 season (Nov 3, 2025 -
  Apr 6, 2026), three snapshots per game day: **night_before_22** (10:00 PM ET the prior evening),
  **early_07** (7:00 AM ET), **morning_1015** (10:15 AM ET, the current live window). Pulled by
  `cbb/hist_odds.py` into `cbb/data/hist_totals_2026.csv.gz`.
- Results and the CBBD closing total from `cbb/data/games_2026` / `lines_2026`.
- Caveat: 2026 is development data (examined in the opener analysis). This is a historical check of
  timing at timestamped prices, not an untouched test; a pass leads to prospective confirmation, not money.

## Model and bet rule (fixed; no tuning)
- Model: A0 TOTALS exactly as in production (`ratings.TOTALS`: k_prior 12, carry 0.85, k_tempo 6,
  lam3 0.5), walk-forward, ratings through the previous day's finals only.
- A bet in a window: |model total - book total| >= 4 at that book's number in that snapshot, game not yet
  tipped. Side = over if model above the number. One bet per game per window.
- Price: best of three. The book with the most favorable number for our side; ties broken by the better
  price. Also reported: DraftKings only. Graded at the American price logged; push returns the stake.
- Games: D1 vs D1, both teams matched to CBBD, final score available.

## Metrics
- Per window: bets, record, units, ROI with date-clustered 95% bootstrap CI (2,000 resamples).
- Paired comparison on games bet in BOTH windows: ROI(early window) - ROI(morning_1015), date-clustered CI.
- Coverage: share of the day's games with a line in each window (an earlier window with thin coverage is
  reported, not excluded).
- Supporting only: movement from each window to the CBBD close on the model's side.

## Decision rule
Primary window = **early_07** (night_before_22 is secondary because coverage is expected to be thin).

1. **SHELVE** (cancel the plan before the Jan 12, 2027 renewal, CBB stays research only) if the primary-window
   ROI (best of three) is <= 0%, OR it is not better than morning_1015 on the paired comparison.
2. **CONFIRM PROSPECTIVELY** if the primary-window ROI is > 0% AND exceeds morning_1015 on the paired
   comparison: add a live 7:00 AM ET (and 10:00 PM prior-night) snapshot to the shadow log from that point,
   keep the plan one more month, and re-decide on the prospective results with the same rule.
3. Real money is NOT on the table from this test under any result. Any real-money proposal needs the
   prospective confirmation plus the replacement rule in the A/B/C design (section 6).

If night_before_22 clears rule 2 and early_07 does not, that is reported but treated as a new hypothesis
for prospective confirmation, not a pass.
