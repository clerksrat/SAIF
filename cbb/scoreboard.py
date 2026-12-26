"""SAIF CBB scoreboard: report only, never a filter. -> cbb/reports/scoreboard.md (+ CSVs).

Graded exactly like the frozen v1 shadow test (cbb/shadow_review.py, reused, not copied): each book's logged
morning quote at FanDuel / DraftKings / BetRivers, side candidate |model - line| >= 3, total >= 4, best of the
three books, graded at the logged American price; win pays the price, loss -1 unit, push 0.

Views: overall per model, by gap size, by month, per team (sides: was the model BACKING or FADING the team;
totals: games involving the team, over or under). Nothing here feeds back into picks.

Sample-size labels (shown next to every percentage, always with W-L-P and n):
  n < 20        NOISE        -- e.g. 30% over 5 picks is not a verdict
  20 <= n < 100 SMALL        -- 95% Wilson interval shown; still mostly noise
  n >= 100      READ         -- 95% interval shown; break-even at -110 is 52.4%
n counts decided picks (wins + losses); pushes are shown but excluded from the hit rate.

    python3 cbb/scoreboard.py
"""
import math
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
OUT = HERE / 'reports'
NOISE_N, READ_N = 20, 100
GAP_BINS = {'side': [3, 4, 6, 9, 99], 'total': [4, 6, 9, 12, 99]}
MODELS = ['A0', 'A1', 'C1']


def label(n):
    return 'NOISE' if n < NOISE_N else ('SMALL' if n < READ_N else 'READ')


def wilson(w, n, z=1.96):
    if n == 0:
        return (np.nan, np.nan)
    p = w / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return c - h, c + h


def stats(x):
    """W-L-P, hit rate, interval, units, ROI and label for a frame with 'res' and 'units'."""
    w, l, p = int((x.res > 0).sum()), int((x.res < 0).sum()), int((x.res == 0).sum())
    n = w + l
    lo, hi = wilson(w, n)
    return {'W': w, 'L': l, 'P': p, 'n': n, 'hit': w / n if n else np.nan, 'ci_lo': lo, 'ci_hi': hi,
            'units': float(x.units.sum()), 'roi': float(x.units.sum() / (n + p)) if n + p else np.nan, 'label': label(n)}


def fmt(s):
    rec = f"{s['W']}-{s['L']}-{s['P']}"
    if not s['n']:
        return f'{rec} | n=0 | - | - | NOISE'
    pct = f"{s['hit'] * 100:.1f}%"
    ci = '' if s['label'] == 'NOISE' else f" ({s['ci_lo'] * 100:.0f}-{s['ci_hi'] * 100:.0f}%)"
    return f"{rec} | n={s['n']} | {pct}{ci} | {s['units']:+.2f}u ({s['roi'] * 100:+.1f}%) | {s['label']}"


def graded_picks():
    import shadow_review as sr          # reuse the frozen test's loader and best-of-three rule
    s = sr.load_all()
    rows = []
    for kind in ('side', 'total'):
        for m in MODELS:
            x = sr.best_of_three(s, kind, m)
            if not len(x):
                continue
            x = x[x.final & x.y.notna() & x.odds.notna()].copy()
            x['res'] = x.side * (x.y - x.vm)
            x['units'] = np.where(x.res > 0, sr.payout(x.odds.astype(float)), np.where(x.res < 0, -1.0, 0.0))
            x['kind'], x['model'] = kind, m
            rows.append(x)
    p = pd.concat(rows, ignore_index=True)
    away = s.set_index('game_id').away
    p['away'] = p.game_id.map(away)
    p['gap'] = p.edge.abs()
    p['month'] = pd.to_datetime(p.date).dt.strftime('%Y-%m')
    return p


def table(lines, title, groups):
    lines += [f'\n### {title}\n', '| group | W-L-P | n | hit (95% CI) | units (ROI) | sample |', '|---|---|---|---|---|---|']
    for name, x in groups:
        lines.append(f'| {name} | ' + fmt(stats(x)) + ' |')


def team_rows(p):
    out = []
    side = p[(p.kind == 'side') & (p.model == 'A0')]
    for r in side.itertuples():          # side > 0 = model on the home team
        backed, faded = (r.home, r.away) if r.side > 0 else (r.away, r.home)
        out.append({'team': backed, 'market': 'side', 'role': 'backing', 'res': r.res, 'units': r.units})
        out.append({'team': faded, 'market': 'side', 'role': 'fading', 'res': r.res, 'units': r.units})
    tot = p[(p.kind == 'total') & (p.model == 'A0')]
    for r in tot.itertuples():
        role = 'over' if r.side > 0 else 'under'
        for t in (r.home, r.away):
            out.append({'team': t, 'market': 'total', 'role': role, 'res': r.res, 'units': r.units})
    t = pd.DataFrame(out)
    rows = []
    for (team, market), g in t.groupby(['team', 'market']):
        s = stats(g)
        row = {'team': team, 'market': market, **{k: s[k] for k in ('W', 'L', 'P', 'n', 'hit', 'units', 'label')}}
        for role in (('backing', 'fading') if market == 'side' else ('over', 'under')):
            rs = stats(g[g.role == role])
            row[f'{role}'] = f"{rs['W']}-{rs['L']}-{rs['P']}"
        rows.append(row)
    return pd.DataFrame(rows).sort_values(['market', 'n', 'team'], ascending=[True, False, True])


def write():
    p = graded_picks()
    OUT.mkdir(exist_ok=True)
    first, last = p.date.min(), p.date.max()
    L = ['# SAIF CBB scoreboard (report only, never a filter)\n',
         f'Graded picks {first} to {last}, frozen v1 shadow rules: best of FanDuel / DraftKings / BetRivers morning quote, '
         'side edge >= 3, total edge >= 4, graded at the logged price. Paper only.\n',
         f'**Sample labels:** NOISE = fewer than {NOISE_N} decided picks (no verdict, e.g. 30% over 5 picks); '
         f'SMALL = {NOISE_N}-{READ_N - 1} (95% interval shown, still mostly noise); READ = {READ_N}+. '
         'Break-even at -110 is 52.4%. Pushes are shown, excluded from the hit rate. '
         'Shot-quality picks live in the paper-tracker Sheet and are not in this report.\n']
    L.append('## Overall\n')
    table(L, 'By model and market', [(f'{m} {k}s', p[(p.model == m) & (p.kind == k)]) for k in ('side', 'total') for m in MODELS])
    for k in ('side', 'total'):
        a = p[(p.model == 'A0') & (p.kind == k)]
        b = GAP_BINS[k]
        table(L, f'A0 {k}s by gap size (points between model and the book line)',
              [(f'{lo}-{hi}' if hi < 99 else f'{lo}+', a[(a.gap >= lo) & (a.gap < hi)]) for lo, hi in zip(b[:-1], b[1:])])
        table(L, f'A0 {k}s by month', [(mo, a[a.month == mo]) for mo in sorted(a.month.unique())])
    teams = team_rows(p)
    teams.to_csv(OUT / 'scoreboard_teams.csv', index=False)
    p.drop(columns=[c for c in ('move', 'vp') if c in p]).to_csv(OUT / 'scoreboard_picks.csv.gz', index=False)
    for market, roles in (('side', 'backing / fading'), ('total', 'over / under')):
        tm = teams[teams.market == market]
        L += [f'\n### A0 {market}s by team (top 25 by picks; full list in reports/scoreboard_teams.csv)\n',
              f'Every pick involving the team. Split shows {roles}. '
              + ('A side pick counts for both teams: backing one, fading the other.' if market == 'side'
                 else 'A total pick counts for both teams in the game.') + '\n',
              f'| team | W-L-P | n | hit | sample | {roles} |', '|---|---|---|---|---|---|']
        for r in tm.head(25).itertuples():
            split = f'{r.backing} / {r.fading}' if market == 'side' else f'{r.over} / {r.under}'
            hit = f'{r.hit * 100:.0f}%' if r.n else '-'
            L.append(f'| {r.team} | {r.W}-{r.L}-{r.P} | {r.n} | {hit} | {r.label} | {split} |')
        n_noise = int((tm.label == 'NOISE').sum())
        L.append(f'\n{n_noise} of {len(tm)} teams have fewer than {NOISE_N} decided picks: their percentages are noise.')
    L.append('\nTries ledger (every idea tested, with results): cbb/reports/tries_ledger.md')
    (OUT / 'scoreboard.md').write_text('\n'.join(L) + '\n')
    print(f'[scoreboard] {len(p)} graded picks ({first} to {last}) -> cbb/reports/scoreboard.md')
    return p


if __name__ == '__main__':
    write()
