"""Availability probe: does 'who played' explain model misses, and does the market already know?
Pregame proxy: share of a team's prior minutes (last 10 games) from players who played in its LAST game.
Oracle (leaky, upper bound only): same share using who actually played in THIS game."""
import numpy as np, pandas as pd
from ratings import read, load
p = read('players', set(range(2022, 2027)))
p = p[p.minutes.fillna(0) > 0][['season', 'gameId', 'startDate', 'teamId', 'team', 'athleteId', 'minutes']]
p['t'] = pd.to_datetime(p.startDate, utc=True)
rows = []
for (s, tm), d in p.groupby(['season', 'team']):
    games = d.groupby('gameId').t.first().sort_values().index.tolist()
    byg = {g: d[d.gameId == g].set_index('athleteId').minutes for g in games}
    for k in range(3, len(games)):
        hist = pd.concat([byg[g] for g in games[max(0, k - 10):k]]).groupby(level=0).sum()
        tot = hist.sum()
        last = set(byg[games[k - 1]].index); now = set(byg[games[k]].index)
        rows.append((games[k], tm, hist[hist.index.isin(last)].sum() / tot, hist[hist.index.isin(now)].sum() / tot,
                     hist.max() / tot))
a = pd.DataFrame(rows, columns=['gameId', 'team', 'proxy', 'oracle', 'top'])
a.to_csv('models/avail_2022_2026.csv.gz', index=False)
print(a.describe().round(3))
