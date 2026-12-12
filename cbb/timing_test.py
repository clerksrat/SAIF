"""Entry-timing test (pre-registered in cbb/timing_test_prereg.md). Reads cbb/data/hist_totals_2026.csv.gz.

    python3 cbb/timing_test.py      # -> cbb/timing_test_report.md
"""
import sys
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from ratings import TOTALS, load, read, walk_forward   # noqa: E402
from odds_match import Matcher                          # noqa: E402

SEASON, EDGE, B = 2026, 4.0, 2000
WINDOWS = ['night_before_22', 'early_07', 'morning_1015']
OUT = []
rng = np.random.default_rng(7)


def say(s=''):
    print(s, flush=True)
    OUT.append(s)


def payout(price):
    return np.where(price > 0, price / 100, 100 / -price)


def boot(df, col='pnl'):
    """ROI with date-clustered bootstrap CI."""
    g = df.groupby('game_day')[col].agg(['sum', 'count'])
    s, c = g['sum'].values, g['count'].values
    idx = rng.integers(0, len(g), (B, len(g)))
    r = s[idx].sum(1) / c[idx].sum(1)
    return s.sum() / c.sum(), np.percentile(r, 2.5), np.percentile(r, 97.5)


def main():
    g = load(set(range(2022, SEASON + 1)))
    pred, _ = walk_forward(g, TOTALS, seasons={SEASON})
    fin = g[(g.season == SEASON) & (g.status == 'final')][['id', 'homePoints', 'awayPoints', 'startDate']]
    pred = pred.merge(fin.rename(columns={'id': 'game_id'}), on='game_id')
    pred['actual'] = pred.homePoints + pred.awayPoints
    pred['tip'] = pd.to_datetime(pred.startDate, utc=True)
    l = read('lines', {SEASON})
    close = l[l.overUnder.notna()].groupby('game_id').overUnder.median()
    pred['close'] = pred.game_id.map(close)

    h = pd.read_csv(HERE / 'data' / f'hist_totals_{SEASON}.csv.gz')
    h = h.dropna(subset=['total', 'over_price', 'under_price'])
    m = Matcher(sorted(set(pred.home) | set(pred.away)))
    h['home'] = h.home_team.map(m.team)
    h['away'] = h.away_team.map(m.team)
    h['tip'] = pd.to_datetime(h.commence_time, utc=True)
    unm = h[h.home.isna() | h.away.isna()]
    h = h.dropna(subset=['home', 'away'])
    # join to CBBD games: same pair (either orientation), tip within 3 hours
    p2 = pd.concat([pred, pred.rename(columns={'home': 'away', 'away': 'home'})])
    j = h.merge(p2[['game_id', 'home', 'away', 'tip', 'model_total', 'actual', 'close']], on=['home', 'away'], suffixes=('', '_g'))
    j = j[(j.tip - j.tip_g).abs() <= pd.Timedelta(hours=3)]
    j = j[pd.to_datetime(j.snapshot_utc, utc=True) < j.tip]          # pregame quotes only
    say(f'# CBB entry-timing test, {SEASON - 1}-{str(SEASON)[2:]} totals (pre-registered: cbb/timing_test_prereg.md)\n')
    say(f'- Quotes: {len(h) + len(unm):,}; unmatched to D1 games: {len(unm):,} (mostly non-D1 opponents); '
        f'matched pregame quotes: {len(j):,}; season D1 finals: {len(pred):,}')

    j['edge'] = j.model_total - j.total
    j = j[j.edge.abs() >= EDGE].copy()
    j['side'] = np.where(j.edge > 0, 'over', 'under')
    j['price'] = np.where(j.side == 'over', j.over_price, j.under_price)
    j['num_good'] = np.where(j.side == 'over', -j.total, j.total)          # lower total better for over
    res = np.where(j.side == 'over', j.actual - j.total, j.total - j.actual)
    j['pnl'] = np.where(res > 0, payout(j.price), np.where(res < 0, -1.0, 0.0))
    j['clv'] = np.where(j.side == 'over', j.close - j.total, j.total - j.close)

    def pick(d):   # best of three: best number for our side, then best price; one bet per game per window
        d = d.sort_values(['num_good', 'price'], ascending=[False, False])
        return d.drop_duplicates(['label', 'game_id', 'side'])

    best = pick(j).drop_duplicates(['label', 'game_id'], keep=False)   # drop games where books disagree on side
    dk = j[j.book == 'draftkings'].drop_duplicates(['label', 'game_id'])

    cov = pd.concat([h.assign(m=1)]).groupby('label').odds_id.nunique()
    say('\n## Coverage (games with a pregame total at FD/DK/BR, any match)\n')
    say('| window | games quoted |')
    say('|---|---|')
    for w in WINDOWS:
        say(f'| {w} | {cov.get(w, 0):,} |')

    say(f'\n## Results by window (edge >= {EDGE:g} vs the book number; graded at the logged price)\n')
    say('| window | prices | bets | record | units | ROI (date-clustered 95% CI) | avg CLV vs CBBD close |')
    say('|---|---|---|---|---|---|---|')
    roi = {}
    for nm, d in (('best of three', best), ('DraftKings only', dk)):
        for w in WINDOWS:
            x = d[d.label == w]
            if not len(x):
                continue
            r, lo, hi = boot(x)
            roi[(nm, w)] = r
            wn, ls = int((x.pnl > 0).sum()), int((x.pnl < 0).sum())
            say(f'| {w} | {nm} | {len(x):,} | {wn}-{ls} | {x.pnl.sum():+.1f}u | {r * 100:+.1f}% ({lo * 100:+.1f}% to {hi * 100:+.1f}%) '
                f'| {x.clv.mean():+.2f} |')

    say('\n## Paired: same games bet in both windows (best of three)\n')
    say('| comparison | games | ROI early | ROI 10:15 | difference (95% CI) |')
    say('|---|---|---|---|---|')
    base = best[best.label == 'morning_1015'].set_index('game_id')
    paired = {}
    for w in ('early_07', 'night_before_22'):
        e = best[best.label == w].set_index('game_id')
        k = e.index.intersection(base.index)
        d = pd.DataFrame({'game_day': e.loc[k, 'game_day'], 'a': e.loc[k, 'pnl'], 'b': base.loc[k, 'pnl']})
        d['diff'] = d.a - d.b
        r, lo, hi = boot(d, 'diff')
        paired[w] = r
        say(f'| {w} vs morning_1015 | {len(d):,} | {d.a.mean() * 100:+.1f}% | {d.b.mean() * 100:+.1f}% '
            f'| {r * 100:+.1f} pts ({lo * 100:+.1f} to {hi * 100:+.1f}) |')

    say('\n## Exploratory (NOT pre-registered): where the window gap comes from\n')
    say('| group | bets | ROI |')
    say('|---|---|---|')
    e, mo = set(best[best.label == 'early_07'].game_id), set(base.index)
    for lab, w, ids in (('7 AM bet, still a bet at 10:15', 'early_07', e & mo),
                        ('7 AM bet, edge gone by 10:15 (line moved our way)', 'early_07', e - mo),
                        ('10:15-only bet (edge appeared after 7 AM)', 'morning_1015', mo - e)):
        x = best[(best.label == w) & best.game_id.isin(ids)]
        say(f'| {lab} | {len(x):,} | {x.pnl.mean() * 100:+.1f}% |')

    p = roi.get(('best of three', 'early_07'), np.nan)
    passed = p > 0 and paired.get('early_07', -1) > 0
    say('\n## Decision (pre-registered rule)\n')
    say(f'- early_07 ROI (best of three): {p * 100:+.1f}%; paired vs morning_1015: {paired.get("early_07", np.nan) * 100:+.1f} pts.')
    say('- **' + ('CONFIRM PROSPECTIVELY: add live 7:00 AM (and 10 PM) snapshots; keep the plan one more month.' if passed
                  else 'SHELVE: cancel the Odds API plan before Jan 12, 2027; CBB stays research only.') + '**')
    nb = roi.get(('best of three', 'night_before_22'), np.nan)
    if not passed and nb > 0 and paired.get('night_before_22', -1) > 0:
        say('- night_before_22 cleared the bar on its own: reported as a NEW hypothesis for prospective confirmation, not a pass.')
    (HERE / 'timing_test_report.md').write_text('\n'.join(OUT) + '\n')


if __name__ == '__main__':
    main()
