"""Health status for the CBB dry run -> cbb/state/status.json (committed with the morning board).

Read by the page banner (cbb_page.banner) and by the cloud daily health check, which cannot see
the Pi's credits file. Anything in `problems` shows as a red banner on docs/cbb.html.

    python3 cbb/status.py      # print today's status without writing
"""
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
ET = ZoneInfo('America/New_York')
OUT = HERE / 'state' / 'status.json'
CREDITS = ROOT / 'cbb_data' / 'odds' / 'credits.json'
FLOOR = 150          # same floor as snapshot_cbb_close.CREDIT_FLOOR
LOW = 300            # warn before the floor is hit


def build(today, now, n_board=0, n_odds=0):
    s = {'date': str(today), 'written_utc': now.isoformat(timespec='seconds'),
         'board_games': int(n_board), 'board_with_odds': int(n_odds), 'problems': [], 'warnings': []}
    try:
        cr = json.loads(CREDITS.read_text())
        s['credits_remaining'], s['credits_checked_utc'] = int(cr['remaining']), cr.get('checked_utc')
    except (OSError, ValueError, KeyError):
        s['credits_remaining'] = None
        s['warnings'].append('Odds API credit count unknown (no credits file on the Pi).')
    c = s['credits_remaining']
    s['snapshots_paused'] = c is not None and c < FLOOR
    if s['snapshots_paused']:
        s['problems'].append(f'Closing-line snapshots PAUSED: {c} Odds API credits left (floor {FLOOR}). '
                             'No CLV vs our own close until credits reset.')
    elif c is not None and c < LOW:
        s['warnings'].append(f'Odds API credits low: {c} left; snapshots pause below {FLOOR}.')

    if n_board and n_odds < 0.5 * n_board:
        s['problems'].append(f'Morning prices missing: only {n_odds} of {n_board} games got an Odds API line today.')

    sh = HERE / 'state' / 'shadow_entries.csv'
    if sh.exists():
        d = pd.read_csv(sh, usecols=lambda col: col in ('date', 'fd_spread_home', 'dk_spread_home', 'br_spread_home'))
        d = d[d.date == str(today)]
        s['shadow_rows_today'] = len(d)
        for b in ('fd', 'dk', 'br'):
            col = f'{b}_spread_home'
            s[f'{b}_quote_share'] = round(float(d[col].notna().mean()), 2) if len(d) and col in d else None
        if len(d) and all((s.get(f'{b}_quote_share') or 0) < 0.5 for b in ('fd', 'dk', 'br')):
            s['problems'].append('Shadow test: book prices (FD/DK/BR) missing for most of today\'s games.')

    cl = HERE / 'state' / 'closing_lines.csv'
    yday = today - timedelta(days=1)
    if cl.exists():
        c2 = pd.read_csv(cl, usecols=['snapshot_utc', 'commence_time'])
        tip = pd.to_datetime(c2.commence_time, utc=True).dt.tz_convert(ET).dt.date
        s['close_rows_yesterday'] = int((tip == yday).sum())
        s['last_close_snapshot_utc'] = str(c2.snapshot_utc.max())
        last = pd.Timestamp(c2.snapshot_utc.max()).tz_convert(ET).date()
        if (today - last).days >= 2 and n_board:
            s['problems'].append(f'No closing-line snapshots since {last:%b %-d}.')
    return s


def write(today, now, n_board=0, n_odds=0):
    s = build(today, now, n_board, n_odds)
    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text(json.dumps(s, indent=1) + '\n')
    for p in s['problems']:
        print(f'[status] PROBLEM: {p}')
    for w in s['warnings']:
        print(f'[status] warning: {w}')
    return s


if __name__ == '__main__':
    now = datetime.now(timezone.utc)
    print(json.dumps(build(now.astimezone(ET).date(), now), indent=1))
