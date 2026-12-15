"""Three angles from the Boyd's Bets guide / Reddit post, tested on our own data (2026-12-15). Exploratory; A0 unchanged.

1. Altitude: home teams at 4,000+ ft vs everyone else.
2. Big home favorites (closing spread -12 to -17): road underdog cover rate, alone and with A0's opinion.
3. Rest: days since each team's previous game (any opponent), effect on sides and totals.

Market claims are checked on 2014-21 (older) and 2022-26 (recent) separately; this season (2027) shown apart.
Model-based checks use A0 walk-forward predictions for 2022-26 (cbb/models/avail_join.csv.gz).

    python3 cbb/angles_test.py   -> cbb/angles_report.md
"""
from pathlib import Path

import numpy as np
import pandas as pd

from ratings import load, read

HERE = Path(__file__).resolve().parent
ALT = {'Air Force', 'Wyoming', 'Colorado', 'Denver', 'Colorado State', 'Northern Colorado', 'New Mexico', 'Utah',
       'Utah State', 'Weber State', 'BYU', 'Utah Valley', 'Montana State', 'Southern Utah', 'Idaho State', 'Nevada',
       'Northern Arizona'}
OUT = []
rng = np.random.default_rng(3)


def say(s=''):
    print(s, flush=True)
    OUT.append(s)


def rec(x):
    """x: +1 win, -1 loss, 0 push -> 'W-L pct'"""
    w, l = int((x > 0).sum()), int((x < 0).sum())
    return f'{w}-{l} ({w / (w + l) * 100:.1f}%)' if w + l else '-'


def ci(y, groups, B=1000):
    """mean and date-clustered 95% CI"""
    df = pd.DataFrame({'y': y.values, 'g': groups.values}).groupby('g').y.agg(['sum', 'count'])
    s, c = df['sum'].values, df['count'].values
    idx = rng.integers(0, len(df), (B, len(df)))
    r = s[idx].sum(1) / c[idx].sum(1)
    return f'{s.sum() / c.sum():+.2f} ({np.percentile(r, 2.5):+.2f} to {np.percentile(r, 97.5):+.2f})'


def main():
    raw = pd.concat([pd.read_csv(f) for f in sorted((HERE / 'data').glob('games_20*.csv.gz'))])
    raw['t'] = pd.to_datetime(raw.startDate, utc=True)
    long = pd.concat([raw[['id', 'season', 't', 'homeTeam']].rename(columns={'homeTeam': 'team'}),
                      raw[['id', 'season', 't', 'awayTeam']].rename(columns={'awayTeam': 'team'})]).sort_values('t')
    long['rest'] = long.groupby(['season', 'team']).t.diff().dt.total_seconds() / 86400
    rest = long.set_index(['id', 'team']).rest

    g = load(set(range(2014, 2028)))
    L = read('lines').groupby('game_id').agg(cs=('spread', 'median'), ct=('overUnder', 'median'))
    g = g[g.status == 'final'].merge(L, left_on='id', right_index=True)
    g['neutral'] = g.neutralSite.astype(str) == 'True'
    g['m'], g['tot'] = g.homePoints - g.awayPoints, g.homePoints + g.awayPoints
    g['ats'] = g.m + g.cs                      # >0 home covered
    g['ou'] = g.tot - g.ct
    g['era'] = np.select([g.season <= 2021, g.season <= 2026], ['2014-21', '2022-26'], '2027 so far')
    g['day'] = pd.to_datetime(g.startDate, utc=True).dt.date
    g['hr'] = [rest.get((i, t), np.nan) for i, t in zip(g.id, g.homeTeam)]
    g['ar'] = [rest.get((i, t), np.nan) for i, t in zip(g.id, g.awayTeam)]

    a = pd.read_csv(HERE / 'models' / 'avail_join.csv.gz')[['game_id', 'model_margin', 'model_total']]
    g = g.merge(a, left_on='id', right_on='game_id', how='left')
    g['res_m'] = g.m - g.model_margin           # >0: home did better than A0 said
    g['res_t'] = g.tot - g.model_total

    say('# Angle tests: altitude, big home favorites, rest (2026-12-15)\n')
    say(f'D1-vs-D1 finals with a CBBD closing line: {len(g):,} (2014-2027). Exploratory; A0 unchanged.\n')

    # 1. altitude
    say('## 1. Altitude home teams (4,000+ ft, 17 schools)\n')
    h = g[~g.neutral]
    say('| era | group | games | home ATS vs close | A0 residual, pts (home better than model +) |')
    say('|---|---|---|---|---|')
    for era in ('2014-21', '2022-26', '2027 so far'):
        for lab, mk in (('altitude', h.homeTeam.isin(ALT)), ('everyone else', ~h.homeTeam.isin(ALT))):
            x = h[(h.era == era) & mk]
            r = ci(x.res_m.dropna(), x.loc[x.res_m.notna(), 'day']) if x.res_m.notna().sum() > 30 else '-'
            say(f'| {era} | {lab} | {len(x):,} | {rec(np.sign(x.ats))} | {r} |')

    # 2. big home favorites
    say('\n## 2. Home favorites of 12 to 17 (closing spread), road underdog side\n')
    b = h[(h.cs <= -12) & (h.cs >= -17)]
    say('| era | games | road dog ATS |')
    say('|---|---|---|')
    for era in ('2014-21', '2022-26', '2027 so far'):
        x = b[b.era == era]
        say(f'| {era} | {len(x):,} | {rec(-np.sign(x.ats))} |')
    x = b[b.model_margin.notna() & (b.era == '2022-26')]
    agree = (x.model_margin < -x.cs)            # A0 likes the dog (home wins by less than the spread)
    say(f'\nWith A0 (2022-26): A0 also on the dog {rec(-np.sign(x[agree].ats))}; A0 on the favorite {rec(-np.sign(x[~agree].ats))}.')
    xb = x.assign(adj=x.model_margin - 0.53)    # A0 with the home-bias fix from model_fixes_report.md
    ag2 = xb.adj < -xb.cs
    say(f'A0 with the -0.53 home-bias fix on the dog: {rec(-np.sign(xb[ag2].ats))}.')

    # 3. rest
    say('\n## 3. Rest (days since previous game)\n')
    r = g.dropna(subset=['hr', 'ar']).copy()
    r['hb'] = pd.cut(r.hr, [0, 1.5, 2.5, 3.5, 99], labels=['1', '2', '3', '4+'])
    r['ab'] = pd.cut(r.ar, [0, 1.5, 2.5, 3.5, 99], labels=['1', '2', '3', '4+'])
    r['diff'] = (r.hr.clip(upper=7) - r.ar.clip(upper=7))
    say('Sides: home-minus-away rest gap (days, capped at 7). ATS = home side vs the close.\n')
    say('| rest gap | era | games | home ATS | A0 residual (2022-26) |')
    say('|---|---|---|---|---|')
    for lab, mk in (('home 2+ days more', r['diff'] >= 2), ('even (±1)', r['diff'].abs() <= 1), ('away 2+ days more', r['diff'] <= -2)):
        for era in ('2014-21', '2022-26'):
            x = r[mk & (r.era == era)]
            rm = ci(x.res_m.dropna(), x.loc[x.res_m.notna(), 'day']) if era == '2022-26' and x.res_m.notna().sum() > 30 else ''
            say(f'| {lab} | {era} | {len(x):,} | {rec(np.sign(x.ats))} | {rm} |')
    say('\nTotals: both teams on 1 day of rest (back-to-back) vs the rest. O/U = vs the closing total.\n')
    say('| group | era | games | over-under | A0 total residual (2022-26) |')
    say('|---|---|---|---|---|')
    short = (r.hr <= 1.5) | (r.ar <= 1.5)
    for lab, mk in (('either team on 1 day', short), ('both 2+ days', ~short)):
        for era in ('2014-21', '2022-26'):
            x = r[mk & (r.era == era) & r.ou.notna()]
            rt = ci(x.res_t.dropna(), x.loc[x.res_t.notna(), 'day']) if era == '2022-26' and x.res_t.notna().sum() > 30 else ''
            say(f'| {lab} | {era} | {len(x):,} | {rec(np.sign(x.ou))} | {rt} |')
    (HERE / 'angles_report.md').write_text('\n'.join(OUT) + '\n')


if __name__ == '__main__':
    main()
