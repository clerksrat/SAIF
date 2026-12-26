"""Hard-stop data gates for the daily CBB run. A failed gate ends the run as RUN_FAILURE, loudly.

Data checks only: no model, feature, threshold, pick or grading rule changes. Called from run_cbb.main()
after the board is built and BEFORE anything is logged, so a bad day never writes entries, shadow or
candidate rows. A genuine no-game day ends as NO_SLATE (not a failure).

Exact rules (each failure names its gate):
  G1 PULL       CBBD pull for this run returned success. (Skipped, with a note, under --skip-pull.)
  G2 STALE      Of D1-vs-D1 games with tip between now-72h and now-6h (postponed/cancelled excluded), fail if
                at least STALE_MIN_GAMES are not 'final' AND they are more than STALE_MAX_SHARE of that window.
                Catches a games file that stopped updating (e.g. yesterday's games still 'scheduled'). D1-vs-non-D1
                games are excluded: CBBD sometimes never finalizes them (4 such stragglers this season).
                Long freeze: also fail if RECENT_MIN_STUCK or more D1-vs-D1 games that tipped between 6h and
                RECENT_DAYS days ago are still not final -- no 72h window, so a file frozen for days cannot pass
                once the window goes empty. (This season had 0 D1-vs-D1 games stuck as 'scheduled'.) A real
                holiday break passes: its last games are final.
                Both G2 rules skip games stored at exactly midnight ET: CBBD's placeholder for an unannounced tip
                time (mostly tournament slots, some later deleted). Counting them caused false alarms on 8 of
                39 replayed daily snapshots (Nov 21-29).
  G3 COUNT      Cross-source game count. D1-vs-D1 Odds API events tipping on the board date (ET):
                fail if that count >= COUNT_MIN_EVENTS and the board has fewer than COUNT_MIN_SHARE of it.
                Price coverage: fail if the board has >= PRICE_MIN_BOARD games and fewer than
                PRICE_MIN_SHARE of them got an Odds API line. Odds feed unavailable: fail if the board is
                empty (no-slate cannot be confirmed); otherwise the price-coverage rule decides.
  G4 DUPLICATES Board game_id unique; (home, away) unique on the board; no two Odds API events mapping to the
                same board pair; no duplicate game_id in the entries or shadow logs.
  G5 BLANKS     Every board row has game_id, home, away, tip, status, model_margin, model_total; model_total in
                [90, 200]; |model_margin| <= 60; tip on the board date (ET) or before 06:00 ET the next day.
                A missing entry LINE is a game-level exclusion (counted in notes), not a slate failure.
  G6 UNMAPPED   An Odds API event on the board date where one team maps and the other does not, and the
                mapped team has a board (D1-vs-D1) game within 3 hours: the unmapped name is a D1 team
                missing from cbb/odds_match.py ALIASES.
  NO_SLATE      Board empty, G1/G2 pass, Odds feed fetched, and 0 D1-vs-D1 Odds API events on the board date.
"""
from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

import pandas as pd

ET = ZoneInfo('America/New_York')
STALE_MIN_GAMES, STALE_MAX_SHARE = 2, 0.05
RECENT_MIN_STUCK, RECENT_DAYS = 3, 14
COUNT_MIN_EVENTS, COUNT_MIN_SHARE = 3, 0.80
PRICE_MIN_BOARD, PRICE_MIN_SHARE = 5, 0.50
REQUIRED = ['game_id', 'home', 'away', 'tip', 'status', 'model_margin', 'model_total']
RUN_OK, NO_SLATE, RUN_FAILURE = 'OK', 'NO_SLATE', 'RUN_FAILURE'


def d1_teams(games):
    """Teams that played a D1-vs-D1 game this season (both conferences present)."""
    d1 = games[games.homeConference.notna() & games.awayConference.notna()]
    return set(d1.homeTeam) | set(d1.awayTeam)


def _et_date(ts):
    return ts.tz_convert(ET).date() if ts.tzinfo else ts.tz_localize('UTC').tz_convert(ET).date()


def check(today, now, games, board, odds_raw, matcher, pull_ok, logs=None):
    """Return {'status', 'failures', 'notes', 'counts'}.

    today: board date (ET); now: tz-aware UTC datetime; games: season games frame (CBBD);
    board: today's board (run_cbb.attach_entry_lines output); odds_raw: list of Odds API events or None
    when the feed failed / was skipped; matcher: odds_match.Matcher; pull_ok: True/False, None if skipped;
    logs: optional {name: DataFrame} of persisted logs to check for duplicate game_ids.
    """
    now = pd.Timestamp(now)
    fail, notes, counts = [], [], {}
    n_board = len(board)
    counts['board_games'] = n_board

    # G1 PULL
    if pull_ok is False:
        fail.append('G1 PULL: CBBD pull failed this run -- data on disk may be stale.')
    elif pull_ok is None:
        notes.append('G1 PULL: pull skipped (--skip-pull); freshness checked by G2 only.')

    # G2 STALE
    tip = pd.to_datetime(games.startDate, utc=True, format='ISO8601')
    loc = tip.dt.tz_convert(ET)
    timed = ~((loc.dt.hour == 0) & (loc.dt.minute == 0))        # midnight ET = TBA placeholder, excluded from G2
    win = games[timed & (tip >= now - pd.Timedelta(hours=72)) & (tip <= now - pd.Timedelta(hours=6))
                & ~games.status.isin(['postponed', 'cancelled'])
                & games.homeConference.notna() & games.awayConference.notna()]
    not_final = win[win.status != 'final']
    counts['stale_window_games'], counts['stale_not_final'] = len(win), len(not_final)
    if len(not_final) >= STALE_MIN_GAMES and len(not_final) > STALE_MAX_SHARE * len(win):
        days = sorted({str(_et_date(t)) for t in pd.to_datetime(not_final.startDate, utc=True, format='ISO8601')})
        fail.append(f'G2 STALE: {len(not_final)} of {len(win)} games that tipped 6-72h ago are not final '
                    f'(dates {", ".join(days)}) -- the games file is not updating.')

    lw = games[timed & (tip >= now - pd.Timedelta(days=RECENT_DAYS)) & (tip <= now - pd.Timedelta(hours=6))
               & ~games.status.isin(['postponed', 'cancelled'])
               & games.homeConference.notna() & games.awayConference.notna()]
    stuck = lw[lw.status != 'final']
    counts['stuck_14d'] = len(stuck)
    if len(stuck) >= RECENT_MIN_STUCK and not any(f.startswith('G2') for f in fail):
        days = sorted({str(_et_date(t)) for t in pd.to_datetime(stuck.startDate, utc=True, format='ISO8601')})
        fail.append(f'G2 STALE: {len(stuck)} D1 games from the last {RECENT_DAYS} days are still not final '
                    f'(dates {", ".join(days)}) -- results stopped updating; ratings would be stale.')

    # Odds events on the board date, mapped
    d1 = d1_teams(games)
    ev = []
    if odds_raw is not None:
        for g in odds_raw:
            t = pd.Timestamp(g['commence_time'])
            if _et_date(t) != today:
                continue
            ev.append({'raw_home': g['home_team'], 'raw_away': g['away_team'], 'tip': t,
                       'home': matcher.team(g['home_team']), 'away': matcher.team(g['away_team'])})
    ev = pd.DataFrame(ev, columns=['raw_home', 'raw_away', 'tip', 'home', 'away'])
    d1_ev = ev[ev.home.isin(d1) & ev.away.isin(d1)] if len(ev) else ev
    counts['odds_events_today'], counts['odds_d1_events_today'] = len(ev), len(d1_ev)

    # G3 COUNT + price coverage
    if odds_raw is None:
        notes.append('G3 COUNT: Odds API feed unavailable -- no cross-source count.')
        if n_board == 0:
            fail.append('G3 COUNT: board is empty and the Odds feed is unavailable -- cannot confirm a no-game day.')
    else:
        if len(d1_ev) >= COUNT_MIN_EVENTS and n_board < COUNT_MIN_SHARE * len(d1_ev):
            fail.append(f'G3 COUNT: board has {n_board} D1 games but the Odds API lists {len(d1_ev)} D1-vs-D1 games '
                        f'today -- the CBBD schedule is incomplete.')
    if n_board:
        priced = int(board.entry_src.astype(str).str.startswith('Odds').sum()) if 'entry_src' in board else 0
        counts['board_with_odds_line'] = priced
        if n_board >= PRICE_MIN_BOARD and priced < PRICE_MIN_SHARE * n_board:
            fail.append(f'G3 COUNT: only {priced} of {n_board} board games have an Odds API line -- morning prices missing.')
        no_line = int(board.entry_spread.isna().sum()) if 'entry_spread' in board else n_board
        if no_line:
            notes.append(f'{no_line} game(s) with no entry line: excluded game by game, not a slate failure.')

    # G4 DUPLICATES
    if n_board:
        dup_id = board.game_id[board.game_id.duplicated()].tolist()
        if dup_id:
            fail.append(f'G4 DUPLICATES: game_id repeated on the board: {dup_id[:10]}')
        pair = board[['home', 'away']].fillna('').astype(str).apply(lambda r: tuple(sorted(r)), axis=1)
        if pair.duplicated().any():
            fail.append(f'G4 DUPLICATES: matchup repeated on the board: {pair[pair.duplicated()].tolist()[:10]}')
    if len(ev):
        mp = ev.dropna(subset=['home', 'away'])
        key = mp[['home', 'away']].apply(lambda r: tuple(sorted(r)), axis=1) if len(mp) else pd.Series(dtype=object)
        if len(key) and key.duplicated().any():
            fail.append(f'G4 DUPLICATES: two Odds API events map to the same game: {key[key.duplicated()].tolist()[:10]}')
    for name, df in (logs or {}).items():
        if df is not None and len(df) and 'game_id' in df and df.game_id.duplicated().any():
            fail.append(f'G4 DUPLICATES: {name} has repeated game_ids: {df.game_id[df.game_id.duplicated()].tolist()[:10]}')

    # G5 BLANKS
    if n_board:
        missing = [c for c in REQUIRED if c not in board]
        if missing:
            fail.append(f'G5 BLANKS: board is missing required columns {missing}')
        else:
            bad = board[board[REQUIRED].isna().any(axis=1)]
            if len(bad):
                fail.append(f'G5 BLANKS: {len(bad)} board row(s) with blank required fields: {bad.game_id.tolist()[:10]}')
            mt, mm = pd.to_numeric(board.model_total, errors='coerce'), pd.to_numeric(board.model_margin, errors='coerce')
            odd = board[(mt < 90) | (mt > 200) | (mm.abs() > 60)]
            if len(odd):
                fail.append(f'G5 BLANKS: {len(odd)} board row(s) with impossible projections: {odd.game_id.tolist()[:10]}')
            lo = pd.Timestamp(datetime.combine(today, time(0, 0), ET))
            hi = pd.Timestamp(datetime.combine(today + timedelta(days=1), time(6, 0), ET))
            tips = pd.to_datetime(board.tip, utc=True)
            off = board[(tips < lo) | (tips > hi)]
            if len(off):
                fail.append(f'G5 BLANKS: {len(off)} board row(s) tip outside the board date: {off.game_id.tolist()[:10]}')

    # G6 UNMAPPED D1
    if len(ev) and n_board:
        bt = pd.to_datetime(board.tip, utc=True)
        miss = set()
        for r in ev.itertuples():
            for raw, mapped, other in ((r.raw_home, r.home, r.away), (r.raw_away, r.away, r.home)):
                if pd.isna(mapped) and pd.notna(other):
                    near = ((board.home == other) | (board.away == other)) & ((bt - r.tip).abs() <= pd.Timedelta(hours=3))
                    if near.any():
                        miss.add(raw)
        if miss:
            fail.append(f'G6 UNMAPPED: D1 team name(s) not in cbb/odds_match.py ALIASES: {sorted(miss)}')
        counts['unmapped_d1'] = len(miss)

    if fail:
        status = RUN_FAILURE
    elif n_board == 0:
        status = NO_SLATE
    else:
        status = RUN_OK
    return {'status': status, 'failures': fail, 'notes': notes, 'counts': counts}


def summary(res):
    lines = [f"[gates] {res['status']} | " + ', '.join(f'{k}={v}' for k, v in res['counts'].items())]
    lines += [f'[gates] FAIL {f}' for f in res['failures']]
    lines += [f'[gates] note {n}' for n in res['notes']]
    return '\n'.join(lines)
