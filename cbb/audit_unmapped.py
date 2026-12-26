"""Audit: which Odds API team names this season fail to map to a CBBD team, and which of those are D1.

Read-only. Sources of raw Odds API names already in the repo (no API calls):
  cbb/state/closing_lines.csv   pre-tip snapshots since Nov 7
  cbb/state/early_quotes.csv    10 PM / 7 AM snapshots since Dec 12
A name is classed as a D1 team when its event pairs it, within 3 hours of tip, with a mapped team whose
CBBD game at that time is D1 vs D1 (both teams have a conference). The CBBD opponent is then the
proposed alias target. Unmapped names whose events match no D1-vs-D1 game are listed as non-D1.

    python3 cbb/audit_unmapped.py            # report to stdout
"""
import sys
from pathlib import Path

import pandas as pd

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from odds_match import Matcher  # noqa: E402

SEASON = 2027


def raw_events():
    frames = []
    for f in ('closing_lines.csv', 'early_quotes.csv'):
        p = HERE / 'state' / f
        if p.exists():
            d = pd.read_csv(p, usecols=['commence_time', 'home_team', 'away_team'])
            frames.append(d.assign(src=f))
    e = pd.concat(frames, ignore_index=True).dropna(subset=['home_team', 'away_team'])
    e['tip'] = pd.to_datetime(e.commence_time, utc=True)
    return e.drop_duplicates(['tip', 'home_team', 'away_team'])


def audit(events, games):
    d1g = games[games.homeConference.notna() & games.awayConference.notna()].copy()
    d1g['tip'] = pd.to_datetime(d1g.startDate, utc=True)
    m = Matcher(sorted(set(games.homeTeam) | set(games.awayTeam)))
    rows = []
    for r in events.itertuples():
        h, a = m.team(r.home_team), m.team(r.away_team)
        for raw, mapped, other_raw, other in ((r.home_team, h, r.away_team, a), (r.away_team, a, r.home_team, h)):
            if mapped is not None:
                continue
            target = None
            if other is not None:
                near = d1g[((d1g.homeTeam == other) | (d1g.awayTeam == other)) & ((d1g.tip - r.tip).abs() <= pd.Timedelta(hours=3))]
                if len(near):
                    g = near.iloc[0]
                    target = g.awayTeam if g.homeTeam == other else g.homeTeam
            rows.append({'raw_name': raw, 'd1': target is not None, 'proposed_cbbd': target, 'tip': r.tip})
    if not rows:
        return pd.DataFrame(columns=['raw_name', 'd1', 'proposed_cbbd', 'events', 'first_seen'])
    x = pd.DataFrame(rows)
    return (x.groupby('raw_name').agg(d1=('d1', 'max'), proposed_cbbd=('proposed_cbbd', lambda s: s.dropna().iloc[0] if s.notna().any() else None),
                                      events=('tip', 'size'), first_seen=('tip', 'min'))
             .reset_index().sort_values(['d1', 'events'], ascending=[False, False]))


def main():
    games = pd.read_csv(HERE / 'data' / f'games_{SEASON}.csv.gz')
    ev = raw_events()
    out = audit(ev, games)
    print(f'Odds API events checked: {len(ev):,} ({ev.tip.min():%Y-%m-%d} to {ev.tip.max():%Y-%m-%d})')
    d1 = out[out.d1]
    print(f'\nUNMAPPED D1 TEAMS: {len(d1)}')
    for r in d1.itertuples():
        print(f'  {r.raw_name!r:45s} -> {r.proposed_cbbd!r}  ({r.events} events, first {r.first_seen:%Y-%m-%d})')
    nd = out[~out.d1]
    print(f'\nUnmapped, not matched to any D1-vs-D1 game (non-D1 opponents): {len(nd)}')
    for r in nd.itertuples():
        print(f'  {r.raw_name!r} ({r.events} events)')
    return 1 if len(d1) else 0


if __name__ == '__main__':
    raise SystemExit(main())
