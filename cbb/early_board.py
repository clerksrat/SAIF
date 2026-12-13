"""Early totals board: today's model totals vs the 10 PM / 7 AM book lines already saved by early_snapshot.py.

Prints the plays; logs nothing, publishes nothing, spends no Odds API credits (CBBD pull only).

    python3 cbb/early_board.py              # pulls last night's finals first
    python3 cbb/early_board.py --skip-pull
"""
import argparse
import sys
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from run_cbb import ET, project, pull_cbbd   # noqa: E402
from odds_match import Matcher               # noqa: E402

EDGE = 4.0
NAMES = {'fanduel': 'FanDuel', 'draftkings': 'DraftKings', 'betrivers': 'BetRivers'}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--skip-pull', action='store_true')
    ap.add_argument('--now', help=argparse.SUPPRESS)   # testing only
    a = ap.parse_args()
    now = datetime.now(timezone.utc)
    if a.now:
        now = pd.Timestamp(a.now, tz='UTC').to_pydatetime()
    today = now.astimezone(ET).date()
    f = HERE / 'state' / 'early_quotes.csv'
    if not f.exists():
        raise SystemExit('No early quotes saved yet (cbb/state/early_quotes.csv).')
    q = pd.read_csv(f)
    q = q[(q.game_day == str(today)) & q.total.notna()]
    if not len(q):
        raise SystemExit(f'No 10 PM / 7 AM quotes saved for {today}.')
    if not a.skip_pull:
        pull_cbbd()
    todays, games = project(today)
    m = Matcher(sorted(set(games.homeTeam) | set(games.awayTeam)))
    q = q.assign(home=q.home_team.map(m.team), away=q.away_team.map(m.team)).dropna(subset=['home', 'away'])
    p2 = pd.concat([todays, todays.rename(columns={'home': 'away', 'away': 'home'})])
    j = q.merge(p2[['home', 'away', 'model_total', 'tip']], on=['home', 'away'])
    j['edge'] = j.model_total - j.total
    j = j[j.edge.abs() >= EDGE].copy()
    j['side'] = j.edge.gt(0).map({True: 'Over', False: 'Under'})
    j['price'] = j.over_price.where(j.side == 'Over', j.under_price)
    j['good'] = (-j.total).where(j.side == 'Over', j.total)
    snap = {lab: j[j.label == lab] for lab in ('early_07', 'night_before_22')}
    tag = {}
    for lab in ('night_before_22', 'early_07'):
        for k in snap[lab].groupby(['home', 'away']).groups:
            tag.setdefault(k, []).append('10 PM' if lab == 'night_before_22' else '7 AM')
    use = snap['early_07'] if len(snap['early_07']) else snap['night_before_22']
    best = use.sort_values(['good', 'price'], ascending=False).drop_duplicates(['home', 'away'])
    best = best[best.tip > now].sort_values('edge', key=abs, ascending=False)
    src = 'early_07 (7 AM)' if len(snap['early_07']) else 'night_before_22 (10 PM) -- no 7 AM quotes yet'
    print(f'\n=== Early totals board {today} | lines: {src} | edge >= {EDGE:g} | PAPER ONLY ===\n')
    if not len(best):
        print('No plays.')
        return
    for r in best.itertuples():
        tip = r.tip.tz_convert(ET).strftime('%-I:%M %p')
        print(f'{tip:>8}  {r.away} @ {r.home}: {r.side} {r.total:g} ({int(r.price):+d}) {NAMES.get(r.book, r.book)} '
              f'| model {r.model_total:.1f}, edge {abs(r.edge):.1f} | seen at {", ".join(tag[(r.home, r.away)])}')
    print(f'\n{len(best)} plays. Recorded for the test automatically at 10:15; nothing logged by this script.')


if __name__ == '__main__':
    main()
