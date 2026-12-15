"""Paper-only candidate adjustments, logged next to A0 each morning -> cbb/state/candidates.csv. A0 is unchanged.

Registered 2026-12-15 (cbb/angles_report.md, cbb/model_fixes_report.md), before any live data:
  A5_total  = A0 total - 2.0 when either team played the day before (rest <= 1.5 days).
              Evidence: A0 overshoots back-to-back totals by ~2 pts vs rested games in 2015-21 AND 2022-26;
              edge >= 4 vs CBBD close with the fix: 57.6% (2015-21, out of sample), 53.8% (2022-26).
  A6_margin = A0 margin - 0.53 (A0 overrates the home side by ~0.53 pts, 2022-25 fit, held in 2026).
  Flags: road dog of 12-17 (dogs 53.0% vs close 2022-26), altitude home team, rest days.
Graded later against the same timestamped book prices as the shadow test.
"""
from pathlib import Path

import pandas as pd

HERE = Path(__file__).resolve().parent
OUT = HERE / 'state' / 'candidates.csv'
ALT = {'Air Force', 'Wyoming', 'Colorado', 'Denver', 'Colorado State', 'Northern Colorado', 'New Mexico', 'Utah',
       'Utah State', 'Weber State', 'BYU', 'Utah Valley', 'Montana State', 'Southern Utah', 'Idaho State', 'Nevada',
       'Northern Arizona'}
B2B_ADJ, HOME_BIAS = 2.0, 0.53


def log(board, now, season):
    if not len(board):
        return
    b = board[(board.tip > now) & (board.status != 'final')].copy()
    sched = pd.read_csv(HERE / 'data' / f'games_{season}.csv.gz', usecols=['startDate', 'homeTeam', 'awayTeam'])
    st = pd.to_datetime(sched.startDate, utc=True)

    def rest(team, tip):
        prev = st[((sched.homeTeam == team) | (sched.awayTeam == team)) & (st < tip - pd.Timedelta(hours=6))]
        return round((tip - prev.max()).total_seconds() / 86400, 2) if len(prev) else None

    b['rest_home'] = [rest(h, t) for h, t in zip(b.home, b.tip)]
    b['rest_away'] = [rest(a, t) for a, t in zip(b.away, b.tip)]
    b2b = (b.rest_home.fillna(9) <= 1.5) | (b.rest_away.fillna(9) <= 1.5)
    b['b2b'] = b2b
    b['A5_total'] = (b.model_total - B2B_ADJ * b2b).round(1)
    b['A6_margin'] = (b.model_margin - HOME_BIAS).round(2)
    b['alt_home'] = b.home.isin(ALT) & (b['loc'] != 0)
    b['big_home_fav'] = (b['loc'] != 0) & b.entry_spread.between(-17, -12)
    b['logged_utc'] = now.isoformat(timespec='seconds')
    cols = ['date', 'logged_utc', 'game_id', 'home', 'away', 'rest_home', 'rest_away', 'b2b', 'model_total', 'A5_total',
            'model_margin', 'A6_margin', 'entry_spread', 'entry_total', 'alt_home', 'big_home_fav']
    b = b[cols].round({'model_total': 1, 'model_margin': 2})
    old = pd.read_csv(OUT) if OUT.exists() else pd.DataFrame(columns=cols)
    new = b[~b.game_id.isin(old.game_id)]
    OUT.parent.mkdir(exist_ok=True)
    pd.concat([old, new], ignore_index=True).to_csv(OUT, index=False)
    print(f'[candidates] logged {len(new)} games ({int(new.b2b.sum())} back-to-back, {int(new.big_home_fav.sum())} big home favs)')
