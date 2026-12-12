"""Live EARLY totals snapshots for the prospective timing test (cbb/timing_test_prereg.md).

Cron: 22:00 ET (label night_before_22, for TOMORROW's games) and 07:00 ET (label early_07, today's games).
One call = 1 credit (totals, FanDuel/DraftKings/BetRivers). Appends every book quote to
cbb/state/early_quotes.csv, which the 10:15 run commits with the rest of cbb/state.

    python3 cbb/early_snapshot.py night_before_22
    python3 cbb/early_snapshot.py early_07
"""
import csv
import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlencode
from zoneinfo import ZoneInfo

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(HERE))
from saif_pull_all import http_json          # noqa: E402  (also loads .env)
from snapshot_cbb_close import save_credits  # noqa: E402

ET = ZoneInfo('America/New_York')
URL = 'https://api.the-odds-api.com/v4/sports/basketball_ncaab/odds/'
OUT = HERE / 'state' / 'early_quotes.csv'
FIELDS = ['label', 'game_day', 'snapshot_utc', 'odds_id', 'commence_time', 'home_team', 'away_team',
          'book', 'book_last_update', 'total', 'over_price', 'under_price']


def main():
    label = sys.argv[1] if len(sys.argv) > 1 else ''
    if label not in ('night_before_22', 'early_07'):
        raise SystemExit('usage: early_snapshot.py night_before_22|early_07')
    key = os.environ.get('ODDS_API_KEY', '').strip()
    if not key:
        raise SystemExit('[early] ODDS_API_KEY not set')
    now = datetime.now(timezone.utc)
    day = now.astimezone(ET).date() + (timedelta(days=1) if label == 'night_before_22' else timedelta(0))
    games, headers = http_json(URL + '?' + urlencode({'apiKey': key, 'bookmakers': 'fanduel,draftkings,betrivers',
                                                      'markets': 'totals', 'oddsFormat': 'american'}))
    left = save_credits(headers, f'cbb {label}')
    rows = []
    for g in games:
        tip = datetime.fromisoformat(g['commence_time'].replace('Z', '+00:00'))
        if tip <= now or tip.astimezone(ET).date() != day:
            continue
        for bk in g.get('bookmakers', []):
            for m in bk.get('markets', []):
                if m.get('key') != 'totals':
                    continue
                r = {'label': label, 'game_day': str(day), 'snapshot_utc': now.isoformat(timespec='seconds'),
                     'odds_id': g.get('id'), 'commence_time': g['commence_time'], 'home_team': g.get('home_team'),
                     'away_team': g.get('away_team'), 'book': bk.get('key'),
                     'book_last_update': m.get('last_update') or bk.get('last_update')}
                for o in m.get('outcomes', []):
                    s = (o.get('name') or '').lower()
                    if s in ('over', 'under'):
                        r['total'], r[f'{s}_price'] = o.get('point'), o.get('price')
                rows.append(r)
    new = not OUT.exists()
    with OUT.open('a', newline='', encoding='utf-8') as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        if new:
            w.writeheader()
        w.writerows(rows)
    print(f'[early] {now.astimezone(ET):%a %H:%M} {label}: {len(rows)} quotes for {day} | credits remaining {left}')


if __name__ == '__main__':
    main()
