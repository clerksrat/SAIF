"""Pull LAST SEASON's timestamped NCAAB totals from The Odds API historical endpoint (paid plan).

Question it answers: does betting our totals EARLIER (night before / early morning) beat the
10:15 AM number we log today? Pre-registered rule: claude/SAIF-CBB-ABC-Design.md section 13.

Runs on the Pi (the key lives in .env). Each snapshot = 1 call = 10 credits (totals, 1 region-equivalent:
FanDuel, DraftKings, BetRivers). Default: 3 snapshots a day for the 2025-26 season ~= 470 calls ~= 4,700 credits.
Raw responses are cached in cbb_data/hist_odds/ (re-runs cost nothing); the flat table goes to
cbb/data/hist_totals_<season>.csv.gz, which --push commits so the analysis can run in the cloud.

    python3 cbb/hist_odds.py --dry           # show the plan and credit cost, no calls
    python3 cbb/hist_odds.py --days 2        # small test: first 2 days only
    python3 cbb/hist_odds.py --push          # full pull, then commit + publish the table
"""
import argparse
import csv
import gzip
import json
import os
import subprocess
import sys
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path
from urllib.parse import urlencode
from zoneinfo import ZoneInfo

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT))
from saif_pull_all import http_json   # noqa: E402  (also loads .env)

ET = ZoneInfo('America/New_York')
URL = 'https://api.the-odds-api.com/v4/historical/sports/basketball_ncaab/odds'
BOOKS = 'fanduel,draftkings,betrivers'
RAW = ROOT / 'cbb_data' / 'hist_odds'
# label -> (days before game day, ET clock time)
SNAPS = {'night_before_22': (1, time(22, 0)), 'early_07': (0, time(7, 0)), 'morning_1015': (0, time(10, 15))}
SEASONS = {2026: (date(2025, 11, 3), date(2026, 4, 6))}
STOP_BELOW = 2000          # never let this run eat the credits the live board needs
FIELDS = ['label', 'game_day', 'requested_utc', 'snapshot_utc', 'odds_id', 'commence_time', 'home_team', 'away_team',
          'book', 'book_last_update', 'total', 'over_price', 'under_price']


def plan(season, days=None):
    d0, d1 = SEASONS[season]
    out, d = [], d0
    while d <= d1:
        for lab, (back, t) in SNAPS.items():
            at = datetime.combine(d - timedelta(days=back), t, ET).astimezone(timezone.utc)
            out.append((lab, d, at))
        d += timedelta(days=1)
    if days:
        out = [p for p in out if p[1] < d0 + timedelta(days=days)]
    return out


def fetch(key, at):
    f = RAW / f'{at:%Y-%m-%dT%H%MZ}_totals.json'
    if f.exists():
        return json.loads(f.read_text()), None
    url = URL + '?' + urlencode({'apiKey': key, 'bookmakers': BOOKS, 'markets': 'totals', 'oddsFormat': 'american',
                                 'date': at.strftime('%Y-%m-%dT%H:%M:%SZ')})
    body, headers = http_json(url)
    RAW.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps(body))
    return body, {k.lower(): v for k, v in headers.items()}


def rows(lab, day, at, body):
    snap = body.get('timestamp')
    for g in body.get('data', []):
        tip = datetime.fromisoformat(g['commence_time'].replace('Z', '+00:00'))
        if tip.astimezone(ET).date() != day:      # keep only games played on this game day
            continue
        for bk in g.get('bookmakers', []):
            for m in bk.get('markets', []):
                if m.get('key') != 'totals':
                    continue
                r = {'label': lab, 'game_day': str(day), 'requested_utc': at.isoformat(timespec='seconds'),
                     'snapshot_utc': snap, 'odds_id': g.get('id'), 'commence_time': g['commence_time'],
                     'home_team': g.get('home_team'), 'away_team': g.get('away_team'), 'book': bk.get('key'),
                     'book_last_update': m.get('last_update') or bk.get('last_update')}
                for o in m.get('outcomes', []):
                    side = (o.get('name') or '').lower()
                    if side in ('over', 'under'):
                        r['total'] = o.get('point')
                        r[f'{side}_price'] = o.get('price')
                yield r


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--season', type=int, default=2026)
    ap.add_argument('--days', type=int, help='only the first N game days (test)')
    ap.add_argument('--dry', action='store_true')
    ap.add_argument('--push', action='store_true')
    a = ap.parse_args()
    p = plan(a.season, a.days)
    cached = sum((RAW / f'{at:%Y-%m-%dT%H%MZ}_totals.json').exists() for _, _, at in p)
    print(f'[hist] season {a.season}: {len(p)} snapshots ({cached} cached) -> ~{(len(p) - cached) * 10:,} credits')
    if a.dry:
        return
    key = os.environ.get('ODDS_API_KEY', '').strip()
    if not key:
        raise SystemExit('[hist] ODDS_API_KEY not set')
    out = HERE / 'data' / f'hist_totals_{a.season}.csv.gz'
    n = 0
    with gzip.open(out, 'wt', newline='', encoding='utf-8') as fh:
        w = csv.DictWriter(fh, fieldnames=FIELDS)
        w.writeheader()
        for i, (lab, day, at) in enumerate(p):
            try:
                body, h = fetch(key, at)
            except RuntimeError as e:
                print(f'[hist] {lab} {day}: FAILED {e} -- stopping; rerun resumes from cache')
                break
            for r in rows(lab, day, at, body):
                w.writerow(r)
                n += 1
            if h:
                left = float(h.get('x-requests-remaining') or 1e9)
                if i % 25 == 0 or left < STOP_BELOW:
                    print(f'[hist] {i + 1}/{len(p)} {day} {lab}: credits remaining {left:,.0f} (this call {h.get("x-requests-last")})')
                if left < STOP_BELOW:
                    print(f'[hist] stopping: credits below {STOP_BELOW}; rerun later resumes from cache')
                    break
    print(f'[hist] wrote {n:,} book quotes -> {out}')
    if a.push:
        subprocess.run(['git', 'add', str(out)], cwd=ROOT, check=True)
        if subprocess.run(['git', 'diff', '--cached', '--quiet'], cwd=ROOT).returncode:
            subprocess.run(['git', 'commit', '-q', '-m', f'CBB historical totals {a.season}'], cwd=ROOT, check=True)
            subprocess.run([str(ROOT / 'publish.sh')], cwd=ROOT, check=True)


if __name__ == '__main__':
    main()
