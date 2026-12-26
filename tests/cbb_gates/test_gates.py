"""Each data gate fires on bad data, a good day passes, and a real no-game day is NO_SLATE.

    python3 -m pytest tests/cbb_gates -q
"""
import sys
from datetime import date, datetime, timezone
from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'cbb'))
import gates  # noqa: E402
from odds_match import Matcher  # noqa: E402

TODAY = date(2027, 1, 8)
NOW = datetime(2027, 1, 8, 15, 15, tzinfo=timezone.utc)          # 10:15 ET
TEAMS = ['Duke', 'Kansas', 'UConn', 'Houston', 'Gonzaga', 'Purdue', 'Auburn', 'Tennessee', 'Baylor', 'Arizona']


def games_frame(today_pairs, yesterday_status='final'):
    rows, gid = [], 1
    for h, a in [('Duke', 'Kansas'), ('UConn', 'Houston'), ('Gonzaga', 'Purdue'), ('Auburn', 'Tennessee')]:
        rows.append({'id': gid, 'startDate': '2027-01-07T00:00:00Z', 'status': yesterday_status, 'homeTeam': h,
                     'awayTeam': a, 'homeConference': 'X', 'awayConference': 'Y'}); gid += 1
    for h, a in today_pairs:
        rows.append({'id': gid, 'startDate': '2027-01-09T00:00:00Z', 'status': 'scheduled', 'homeTeam': h,
                     'awayTeam': a, 'homeConference': 'X', 'awayConference': 'Y'}); gid += 1
    return pd.DataFrame(rows)


def board_frame(games):
    b = games[games.startDate == '2027-01-09T00:00:00Z'].rename(columns={'id': 'game_id', 'homeTeam': 'home', 'awayTeam': 'away'})
    b = b.assign(tip=pd.to_datetime(b.startDate, utc=True), model_margin=3.0, model_total=145.0,
                 entry_spread=-3.5, entry_total=144.5, entry_src='Odds API (3 books)')
    return b.reset_index(drop=True)


def odds(pairs):
    return [{'home_team': f'{h} Team', 'away_team': f'{a} Team', 'commence_time': '2027-01-09T00:00:00Z'} for h, a in pairs]


PAIRS = [('Duke', 'Kansas'), ('UConn', 'Houston'), ('Gonzaga', 'Purdue'), ('Auburn', 'Tennessee'), ('Baylor', 'Arizona')]


def run(games, board, odds_raw, pull_ok=True, logs=None):
    return gates.check(TODAY, NOW, games, board, odds_raw, Matcher(TEAMS), pull_ok, logs)


def test_good_day_passes():
    g = games_frame(PAIRS)
    r = run(g, board_frame(g), odds(PAIRS))
    assert r['status'] == gates.RUN_OK, r['failures']
    assert r['failures'] == []


def test_real_no_game_day_is_no_slate():
    g = games_frame([])
    r = run(g, board_frame(g), [])                       # odds feed fetched fine, no games today
    assert r['status'] == gates.NO_SLATE, r['failures']


def test_empty_board_without_odds_cannot_confirm_no_slate():
    g = games_frame([])
    r = run(g, board_frame(g), None)
    assert r['status'] == gates.RUN_FAILURE and any(f.startswith('G3') for f in r['failures'])


def test_g1_pull_failure():
    g = games_frame(PAIRS)
    r = run(g, board_frame(g), odds(PAIRS), pull_ok=False)
    assert r['status'] == gates.RUN_FAILURE and any(f.startswith('G1') for f in r['failures'])


def test_g2_stale_games_file():
    g = games_frame(PAIRS, yesterday_status='scheduled')   # yesterday's games never went final
    r = run(g, board_frame(g), odds(PAIRS))
    assert r['status'] == gates.RUN_FAILURE and any(f.startswith('G2 STALE') for f in r['failures'])


def test_g2_tolerates_one_straggler():
    g = games_frame(PAIRS)
    g.loc[0, 'status'] = 'scheduled'                        # 1 of 4: below the 2-game minimum
    assert run(g, board_frame(g), odds(PAIRS))['status'] == gates.RUN_OK


def test_g2_ignores_non_d1_stragglers():
    g = games_frame(PAIRS)
    extra = pd.DataFrame([{'id': 90 + i, 'startDate': '2027-01-07T00:00:00Z', 'status': 'scheduled', 'homeTeam': 'Duke',
                           'awayTeam': f'NAIA {i}', 'homeConference': 'X', 'awayConference': None} for i in range(3)])
    g = pd.concat([g, extra], ignore_index=True)           # 3 D1-vs-non-D1 games never finalized by CBBD
    assert run(g, board_frame(g), odds(PAIRS))['status'] == gates.RUN_OK


def test_g3_schedule_incomplete():
    g = games_frame(PAIRS[:2])                             # CBBD has 2 games, Odds API lists 5
    r = run(g, board_frame(g), odds(PAIRS))
    assert r['status'] == gates.RUN_FAILURE and any('schedule is incomplete' in f for f in r['failures'])


def test_g3_prices_missing():
    g = games_frame(PAIRS)
    b = board_frame(g)
    b['entry_src'] = 'CBBD'                                 # no Odds API line for any game
    r = run(g, b, odds(PAIRS))
    assert r['status'] == gates.RUN_FAILURE and any('morning prices missing' in f for f in r['failures'])


def test_one_game_without_a_line_is_a_game_level_exclusion():
    g = games_frame(PAIRS)
    b = board_frame(g)
    b.loc[0, ['entry_spread', 'entry_total', 'entry_src']] = [float('nan'), float('nan'), '']
    r = run(g, b, odds(PAIRS))
    assert r['status'] == gates.RUN_OK and any('excluded game by game' in n for n in r['notes'])


def test_g4_duplicate_board_row():
    g = games_frame(PAIRS)
    b = board_frame(g)
    b = pd.concat([b, b.iloc[[0]]], ignore_index=True)
    r = run(g, b, odds(PAIRS))
    assert r['status'] == gates.RUN_FAILURE and any(f.startswith('G4') for f in r['failures'])


def test_g4_duplicate_odds_event():
    g = games_frame(PAIRS)
    r = run(g, board_frame(g), odds(PAIRS) + odds(PAIRS[:1]))
    assert r['status'] == gates.RUN_FAILURE and any('two Odds API events' in f for f in r['failures'])


def test_g4_duplicate_in_persisted_log():
    g = games_frame(PAIRS)
    r = run(g, board_frame(g), odds(PAIRS), logs={'entries log': pd.DataFrame({'game_id': [1, 2, 2]})})
    assert r['status'] == gates.RUN_FAILURE and any('entries log' in f for f in r['failures'])


@pytest.mark.parametrize('col,val', [('model_total', float('nan')), ('home', None), ('tip', pd.NaT),
                                     ('model_total', 400.0), ('model_margin', 75.0)])
def test_g5_blank_or_impossible_required_field(col, val):
    g = games_frame(PAIRS)
    b = board_frame(g)
    b[col] = b[col].astype(object)
    b.at[0, col] = val
    r = run(g, b, odds(PAIRS))
    assert r['status'] == gates.RUN_FAILURE and any(f.startswith('G5') for f in r['failures'])


def test_g5_tip_off_the_board_date():
    g = games_frame(PAIRS)
    b = board_frame(g)
    b.at[0, 'tip'] = pd.Timestamp('2027-01-12T00:00:00Z')
    r = run(g, b, odds(PAIRS))
    assert r['status'] == gates.RUN_FAILURE and any('outside the board date' in f for f in r['failures'])


def test_g6_unmapped_d1_team():
    g = games_frame(PAIRS)
    ev = odds(PAIRS[:4]) + [{'home_team': 'Baylor Team', 'away_team': 'Zona Wildcats', 'commence_time': '2027-01-09T00:00:00Z'}]
    r = run(g, board_frame(g), ev)
    assert r['status'] == gates.RUN_FAILURE and any('G6 UNMAPPED' in f and 'Zona Wildcats' in f for f in r['failures'])


def test_g6_ignores_non_d1_opponent():
    g = games_frame(PAIRS)
    ev = odds(PAIRS) + [{'home_team': 'Duke Team', 'away_team': 'Some D3 College', 'commence_time': '2027-01-09T20:00:00Z'}]
    # Duke's board game tips 00:00Z; a 20:00Z exhibition is 4h away -> not a board game, not flagged
    assert run(g, board_frame(g), ev)['status'] == gates.RUN_OK


def test_live_example_committed_games_file_is_stale():
    """The repo copy of games_2027 stopped at the Dec 23 10:15 ET commit: Dec 23 games still 'scheduled'."""
    f = ROOT / 'cbb' / 'data' / 'games_2027.csv.gz'
    g = pd.read_csv(f)
    d = pd.to_datetime(g.startDate, utc=True).dt.tz_convert('America/New_York').dt.date
    if (d.astype(str).eq('2026-12-23') & g.status.eq('scheduled')).sum() < 2:
        pytest.skip('games file has been refreshed since the Dec 23 commit')
    now = datetime(2026, 12, 26, 15, 15, tzinfo=timezone.utc)
    r = gates.check(date(2026, 12, 26), now, g, pd.DataFrame(), [], Matcher(sorted(set(g.homeTeam) | set(g.awayTeam))), True)
    assert r['status'] == gates.RUN_FAILURE and any(f.startswith('G2 STALE') for f in r['failures'])


@pytest.mark.parametrize('raw,cbbd', [('American Eagles', 'American University'), ('Boston Univ. Terriers', 'Boston University'),
                                      ('Miss Valley St Delta Devils', 'Mississippi Valley State'), ('Tenn-Martin Skyhawks', 'UT Martin'),
                                      ('Prairie View Panthers', 'Prairie View A&M'), ('N Colorado Bears', 'Northern Colorado'),
                                      ("American Int'l Yellow Jackets", None)])
def test_alias_fixes(raw, cbbd):
    g = pd.read_csv(ROOT / 'cbb' / 'data' / 'games_2027.csv.gz')
    assert Matcher(sorted(set(g.homeTeam) | set(g.awayTeam))).team(raw) == cbbd


# ---- long freeze (follow-up, Dec 26): the 72h window goes empty after 3 days; G2 must still fail ----
def _frozen_case(day, with_board, holiday=False):
    g = pd.read_csv(ROOT / 'cbb' / 'data' / 'games_2027.csv.gz')
    d = pd.to_datetime(g.startDate, utc=True, format='ISO8601').dt.tz_convert('America/New_York').dt.date.astype(str)
    if not (d.eq('2026-12-23') & g.status.eq('scheduled')).sum() >= 3:
        pytest.skip('games file has been refreshed since the Dec 23 commit')
    if holiday:                                   # a REAL break: everything through Dec 23 final, nothing until the board date
        g.loc[g.status == 'scheduled', 'status'] = 'final'
    d1 = g[g.homeConference.notna() & g.awayConference.notna()]
    pairs = list(zip(d1.homeTeam.iloc[:20], d1.awayTeam.iloc[:20]))
    tip = f'{day}T23:00:00Z'
    fut = pd.DataFrame([{'id': 900000 + i, 'startDate': tip, 'status': 'scheduled', 'homeTeam': h, 'awayTeam': a,
                         'homeConference': 'X', 'awayConference': 'Y'} for i, (h, a) in enumerate(pairs)])
    board = pd.DataFrame()
    if with_board:
        g = pd.concat([g, fut], ignore_index=True)
        board = fut.rename(columns={'id': 'game_id', 'homeTeam': 'home', 'awayTeam': 'away'}).assign(
            tip=pd.to_datetime(tip, utc=True), model_margin=2.0, model_total=145.0, entry_spread=-2.5, entry_total=144.5,
            entry_src='Odds API (3 books)')
    ev = [{'home_team': h, 'away_team': a, 'commence_time': tip} for h, a in pairs]
    now = datetime.fromisoformat(f'{day}T15:15:00+00:00')
    return gates.check(date.fromisoformat(day), now, g, board, ev, Matcher(sorted(set(g.homeTeam) | set(g.awayTeam))), True)


@pytest.mark.parametrize('day', ['2026-12-28', '2026-12-29'])
@pytest.mark.parametrize('with_board', [False, True])
def test_file_frozen_at_dec23_fails_on_dec28_and_dec29(day, with_board):
    r = _frozen_case(day, with_board)
    assert r['status'] == gates.RUN_FAILURE
    assert any(f.startswith('G2 STALE') for f in r['failures']), r['failures']


@pytest.mark.parametrize('day', ['2026-12-28', '2026-12-29'])
def test_real_holiday_break_passes(day):
    r = _frozen_case(day, True, holiday=True)
    assert r['status'] == gates.RUN_OK, r['failures']


def test_midnight_et_placeholders_are_not_counted_as_stale():
    g = games_frame(PAIRS)
    tba = pd.DataFrame([{'id': 80 + i, 'startDate': '2027-01-08T05:00:00.000Z', 'status': 'scheduled', 'homeTeam': 'Baylor',
                         'awayTeam': 'Arizona', 'homeConference': 'X', 'awayConference': 'Y'} for i in range(5)])
    g = pd.concat([g, tba], ignore_index=True)    # midnight ET = unannounced tip time, not a game that already tipped
    assert run(g, board_frame(g), odds(PAIRS))['status'] == gates.RUN_OK


def test_mixed_timestamp_formats_do_not_crash():
    g = games_frame(PAIRS)
    g.loc[0, 'startDate'] = '2027-01-07T00:00:00.000Z'      # CBBD style next to plain ISO
    assert run(g, board_frame(g), odds(PAIRS))['status'] == gates.RUN_OK


def test_no_g2_false_alarm_in_any_committed_daily_snapshot():
    """Replay G2 against every committed games_2027 snapshot (each was a healthy run): no false alarms."""
    import io
    import subprocess
    log = subprocess.run(['git', 'log', '--format=%H %cI', '--', 'cbb/data/games_2027.csv.gz'], cwd=ROOT,
                         capture_output=True, text=True)
    lines = [l for l in log.stdout.splitlines() if l]
    if log.returncode or len(lines) < 10:
        pytest.skip('git history not available')
    for line in lines:
        h, t = line.split()
        now = pd.Timestamp(t).tz_convert('UTC')
        raw = subprocess.run(['git', 'show', f'{h}:cbb/data/games_2027.csv.gz'], cwd=ROOT, capture_output=True).stdout
        g = pd.read_csv(io.BytesIO(raw), compression='gzip')
        r = gates.check(now.tz_convert('America/New_York').date(), now.to_pydatetime(), g, pd.DataFrame(), [],
                        Matcher(sorted(set(g.homeTeam) | set(g.awayTeam))), True)
        assert not [f for f in r['failures'] if f.startswith('G2')], (t, r['failures'])
