"""Pull college football lines for the bowls / playoff (Odds API consensus + best price + DK/FD/BetRivers) -- one call, 3 credits.

    python3 bowl_lines.py              # print the table, save state/bowl_lines_latest.csv, append state/bowl_line_history.csv
    python3 bowl_lines.py --days 14    # only games kicking off in the next 14 days (default 45)

Needs ODDS_API_KEY (reads ./.env if the variable isn't already set). CFBD_API_KEY is optional: with it, games are
labelled with their bowl name from CFBD /games?seasonType=postseason. No SAIF model numbers here -- bowls need their own
features (opt-outs, motivation, rest), so this is a lines board only.
"""
import argparse
import csv
import json
import os
import statistics
import sys
import time
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo

HERE = Path(__file__).resolve().parent
ODDS_URL = 'https://api.the-odds-api.com/v4/sports/americanfootball_ncaaf/odds/'
CFBD_URL = 'https://api.collegefootballdata.com/games'
SHOP = ['DraftKings', 'FanDuel', 'BetRivers']
ET = ZoneInfo('America/New_York')


def load_env():
    f = HERE / '.env'
    if not f.exists():
        return
    raw = f.read_bytes()
    txt = raw.decode('utf-16') if raw[:2] in (b'\xff\xfe', b'\xfe\xff') else raw.decode('utf-8-sig')
    for line in txt.splitlines():
        line = line.strip()
        if not line or line.startswith('#') or '=' not in line:
            continue
        k, v = line.removeprefix('export ').split('=', 1)
        os.environ.setdefault(k.strip(), v.strip().strip('"\''))


def get_json(url, headers=None, tries=4):
    err = None
    for i in range(tries):
        try:
            req = Request(url, headers={'User-Agent': 'saif-bowl-lines', **(headers or {})})
            with urlopen(req, timeout=60) as r:
                return json.loads(r.read().decode('utf-8')), dict(r.headers)
        except Exception as e:  # network blips: back off and retry
            err = e
            time.sleep(min(2 ** i * 3, 30))
    raise RuntimeError(f'request failed after {tries} tries: {err}')


def consensus(points):
    top = max(Counter(points).values())
    modes = [p for p, n in Counter(points).items() if n == top]
    med = statistics.median(points)
    return min(modes, key=lambda p: (abs(p - med), p))


def summarize(games, now=None, days=45):
    """One row per game from the Odds API payload. Spreads are written from the HOME side (negative = home favoured)."""
    now = now or datetime.now(timezone.utc)
    rows = []
    for g in games:
        ko = datetime.fromisoformat(g['commence_time'].replace('Z', '+00:00'))
        if ko < now or ko > now + timedelta(days=days):
            continue
        home, away = g['home_team'], g['away_team']
        sp, tot, ml_h, ml_a = [], [], [], []
        best_h, best_a = (None, []), (None, [])
        shop = {b: {} for b in SHOP}
        for bk in g.get('bookmakers', []):
            name = bk.get('title') or bk.get('key')
            for m in bk.get('markets', []):
                outs = {o['name']: o for o in m.get('outcomes', [])}
                if m['key'] == 'spreads' and home in outs and away in outs and outs[home].get('point') is not None:
                    hp, ap = float(outs[home]['point']), float(outs[away]['point'])
                    sp.append(hp)
                    if best_h[0] is None or hp > best_h[0]:
                        best_h = (hp, [name])
                    elif hp == best_h[0]:
                        best_h[1].append(name)
                    if best_a[0] is None or ap > best_a[0]:
                        best_a = (ap, [name])
                    elif ap == best_a[0]:
                        best_a[1].append(name)
                    if name in shop:
                        shop[name]['spread'] = f"{hp:+g} ({outs[home].get('price')}) / {ap:+g} ({outs[away].get('price')})"
                elif m['key'] == 'totals':
                    ov = next((o for o in m['outcomes'] if o['name'] == 'Over'), None)
                    if ov and ov.get('point') is not None:
                        tot.append(float(ov['point']))
                        if name in shop:
                            shop[name]['total'] = f"{ov['point']:g} ({ov.get('price')})"
                elif m['key'] == 'h2h' and home in outs and away in outs:
                    ml_h.append(outs[home]['price'])
                    ml_a.append(outs[away]['price'])
        if not sp:
            continue
        rows.append({
            'kickoff_et': ko.astimezone(ET).strftime('%a %b %d %I:%M %p').replace(' 0', ' '),
            'kickoff_utc': ko.strftime('%Y-%m-%dT%H:%M:%SZ'),
            'away': away, 'home': home, 'bowl': '',
            'cons_home_spread': consensus(sp), 'n_books': len(sp),
            'best_home': f"{best_h[0]:+g} ({', '.join(sorted(best_h[1])[:3])})",
            'best_away': f"{best_a[0]:+g} ({', '.join(sorted(best_a[1])[:3])})",
            'cons_total': consensus(tot) if tot else '',
            'ml_home': consensus(ml_h) if ml_h else '', 'ml_away': consensus(ml_a) if ml_a else '',
            **{f'{b}_spread': shop[b].get('spread', '') for b in SHOP},
            **{f'{b}_total': shop[b].get('total', '') for b in SHOP},
        })
    rows.sort(key=lambda r: r['kickoff_utc'])
    return rows


def label_bowls(rows):
    """Optional: attach CFBD postseason names (needs CFBD_API_KEY)."""
    key = os.environ.get('CFBD_API_KEY', '').strip()
    if not key or not rows:
        return
    try:
        year = datetime.now().year if datetime.now().month > 6 else datetime.now().year - 1
        games, _ = get_json(f"{CFBD_URL}?{urlencode({'year': year, 'seasonType': 'postseason'})}",
                            {'Authorization': f'Bearer {key}'})
    except RuntimeError as e:
        print(f'[cfbd] bowl names skipped: {e}')
        return
    sys.path.insert(0, str(HERE))
    from odds_lines import name_ok
    for r in rows:
        k = datetime.fromisoformat(r['kickoff_utc'].replace('Z', '+00:00'))
        for g in games:
            try:
                gk = datetime.fromisoformat(g['startDate'].replace('Z', '+00:00'))
            except (KeyError, ValueError):
                continue
            if abs((gk - k).total_seconds()) < 36 * 3600 and (
                    (name_ok(g['homeTeam'], r['home']) and name_ok(g['awayTeam'], r['away'])) or
                    (name_ok(g['homeTeam'], r['away']) and name_ok(g['awayTeam'], r['home']))):
                r['bowl'] = g.get('notes') or ''
                break


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--days', type=int, default=45)
    a = ap.parse_args()
    load_env()
    key = os.environ.get('ODDS_API_KEY', '').strip()
    if not key:
        sys.exit('ODDS_API_KEY not set (put it in .env next to this script)')
    url = ODDS_URL + '?' + urlencode({'apiKey': key, 'regions': 'us', 'markets': 'h2h,spreads,totals',
                                      'oddsFormat': 'american'})
    games, hdr = get_json(url)
    rows = summarize(games, days=a.days)
    label_bowls(rows)
    h = {k.lower(): v for k, v in hdr.items()}
    print(f"{len(rows)} games in the next {a.days} days | credits remaining {h.get('x-requests-remaining')} "
          f"(this call {h.get('x-requests-last')})\n")
    for r in rows:
        print(f"{r['kickoff_et']:<18} {r['away']} @ {r['home']}" + (f"  [{r['bowl']}]" if r['bowl'] else ''))
        print(f"    home spread {r['cons_home_spread']:+g} ({r['n_books']} books) | total {r['cons_total']} | "
              f"ML home {r['ml_home']} / away {r['ml_away']}")
        print(f"    best: home {r['best_home']}  away {r['best_away']}")
        for b in SHOP:
            if r[f'{b}_spread']:
                print(f"    {b:<10} {r[f'{b}_spread']}  total {r[f'{b}_total']}")
    state = HERE / 'state'
    state.mkdir(exist_ok=True)
    if rows:
        stamp = datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
        with (state / 'bowl_lines_latest.csv').open('w', newline='', encoding='utf-8') as f:
            w = csv.DictWriter(f, fieldnames=list(rows[0]))
            w.writeheader()
            w.writerows(rows)
        hist = state / 'bowl_line_history.csv'
        new = not hist.exists()
        with hist.open('a', newline='', encoding='utf-8') as f:
            w = csv.writer(f)
            if new:
                w.writerow(['snapshot_utc', 'kickoff_utc', 'away', 'home', 'cons_home_spread', 'n_books', 'cons_total', 'ml_home', 'ml_away'])
            for r in rows:
                w.writerow([stamp, r['kickoff_utc'], r['away'], r['home'], r['cons_home_spread'], r['n_books'],
                            r['cons_total'], r['ml_home'], r['ml_away']])
        print(f"\nSaved state/bowl_lines_latest.csv and appended state/bowl_line_history.csv")


if __name__ == '__main__':
    main()
