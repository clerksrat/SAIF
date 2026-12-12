"""A3 candidate: A0 ratings with RECENCY weighting (older games fade with a half-life in days).

Production A0 (ratings.py) is untouched. This module subclasses Season so data rows decay while the
prior (last season, k_prior games' worth) does not. half_life=None reproduces A0 exactly.

    python3 cbb/a3.py          # grid on 2022-25 by MAE (sides and totals), then 2026 dev check -> cbb/a3_report.md
"""
import math
from multiprocessing import Pool
from pathlib import Path

import numpy as np
import pandas as pd

from ratings import SIDES, TOTALS, Params, Season, adjusted, load, read

HERE = Path(__file__).resolve().parent
TUNE, DEV = [2022, 2023, 2024, 2025], [2026]
OUT = []
G = None


def say(s=''):
    print(s, flush=True)
    OUT.append(s)


class DecaySeason(Season):
    def __init__(self, teams, p, prior=None, half_life=None):
        super().__init__(teams, p, prior)
        self.hl = half_life
        self.Ap, self.cp = self.A.copy(), self.c.copy()          # prior part (never decays)
        self.Atp, self.ctp = self.At.copy(), self.ct.copy()

    def decay(self, days):
        if not self.hl or days <= 0:
            return
        f = 0.5 ** (days / self.hl)
        # data part = total - prior; scale it, keep the prior
        self.A = self.Ap + (self.A - self.Ap) * f
        self.c = self.cp + (self.c - self.cp) * f
        self.At = self.Atp + (self.At - self.Atp) * f
        self.ct = self.ctp + (self.ct - self.ctp) * f
        self.sol = None


def walk(games, p, half_life, seasons):
    out, prior = [], None
    for s, sg in games.groupby('season'):
        teams = sorted(set(sg.homeTeam) | set(sg.awayTeam))
        S = DecaySeason(teams, p, prior, half_life)
        last = None
        for d, dg in sg.groupby('date', sort=True):
            if last is not None:
                S.decay((d - last).days)
            last = d
            if s in seasons:
                for r in dg.itertuples():
                    m, tot, poss = S.predict(r.homeTeam, r.awayTeam, r.loc)
                    out.append((r.id, s, d, m, tot))
            for r in dg[dg.status == 'final'].itertuples():
                S.add(r.homeTeam, r.awayTeam, adjusted(r, 'h', p), adjusted(r, 'a', p), r.poss, r.minutes, r.loc)
        prior = S.export()
    return pd.DataFrame(out, columns=['game_id', 'season', 'date', 'model_margin', 'model_total'])


def init():
    global G
    G = load(set(range(2021, 2027)))
    G = G.merge(read('lines').groupby('game_id').agg(close_spread=('spread', 'median'), close_total=('overUnder', 'median')),
                left_on='id', right_index=True, how='left')


def score(args):
    kind, hl = args
    p = SIDES if kind == 'sides' else TOTALS
    d = walk(G, p, hl, set(TUNE + DEV)).merge(G[['id', 'status', 'homePoints', 'awayPoints', 'close_spread', 'close_total']]
                                               .rename(columns={'id': 'game_id'}), on='game_id')
    d = d[d.status == 'final']
    y = (d.homePoints - d.awayPoints) if kind == 'sides' else (d.homePoints + d.awayPoints)
    pred = d.model_margin if kind == 'sides' else d.model_total
    mkt = -d.close_spread if kind == 'sides' else d.close_total
    res = {}
    for nm, ss in (('tune', TUNE), ('dev', DEV)):
        m = d.season.isin(ss) & mkt.notna()
        res[nm] = ((y - pred)[m].abs().mean(), (mkt - pred)[m].abs().mean(), int(m.sum()))
    return kind, hl, res, d[['game_id', 'season', 'date', 'model_margin', 'model_total']]


def main():
    init()
    grid = [(k, hl) for k in ('sides', 'totals') for hl in (None, 120, 60, 40, 25)]
    with Pool(2, initializer=init) as pool:
        res = pool.map(score, grid)
    say('# A3 candidate: recency-weighted ratings\n')
    say('Walk-forward; half-life chosen on 2022-25 only; 2026 shown as a development check. '
        '"vs close" = how far the model sits from the closing line (lower = closer to the market).\n')
    say('| market | half-life (days) | tune MAE vs result | tune MAE vs close | 2026 MAE vs result | 2026 MAE vs close |')
    say('|---|---|---|---|---|---|')
    preds = {}
    for kind, hl, r, d in res:
        preds[(kind, hl)] = d
        say(f'| {kind} | {hl or "none (A0)"} | {r["tune"][0]:.3f} | {r["tune"][1]:.3f} | {r["dev"][0]:.3f} | {r["dev"][1]:.3f} |')
    for kind in ('sides', 'totals'):
        best = min((x for x in res if x[0] == kind), key=lambda x: x[2]['tune'][0])
        say(f'\nChosen half-life for {kind} (by tune MAE vs result): **{best[1] or "none"}**')
        best[3].to_csv(HERE / 'models' / f'a3_{kind}_preds.csv.gz', index=False)
    (HERE / 'a3_report.md').write_text('\n'.join(OUT) + '\n')


if __name__ == '__main__':
    main()
