"""SAIF board builder: score a week with Alpha + Beta and write site/index.html.

Replaces the week-hardcoded scripts (build_week6_board / build_week6_html /
add+inject_injuries). Run after saif_pull_all.py.

    python build_board.py --week 7
    python build_board.py --week 7 --season 2026 --out site

Project layout it expects (relative to this file):
    cfb_fullseason_data_<season>/        <- written by saif_pull_all.py
        expanded_features.csv
        raw/*.json                       (CFBD cache; /games used for opponent ratings)
        sportsdataio/raw/injured_players.json, teams.json   (optional)
    models/fitted_model.json             Alpha (frozen)
    models/beta_model.json               Beta (reconstruction)
    models/cfbd_conferences_2022-2025.csv
    models/summary.json                  backtest buckets table
    assets/logo_tag.txt                  <img ...> tag with the SAIF logo
Writes: docs/index.html (the published page) and state/week<N>_scored.pkl (opening lines, so line moves persist)
"""
import argparse
import glob
import html as htmlmod
import json
import pickle
import re
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

from saif_policy import SHRINK_K, PLAY_MIN, TRACKED_BANDS, is_p4_conf_game, gamma_pick, lock_entries

HERE = Path(__file__).resolve().parent
RATING_ALPHA = 8.0
e = htmlmod.escape
fmt = lambda x: ('+' if x > 0 else '−' if x < 0 else '') + f'{abs(x):.2f}'

FEATURE_LABELS = {
    'diff_ppa': 'Net PPA (efficiency)', 'diff_successRate': 'Success rate',
    'diff_explosiveness': 'Explosiveness', 'diff_pointsPerOpportunity': 'Points per opportunity',
    'diff_havoc_total': 'Havoc rate', 'diff_turnover_margin': 'Turnover margin',
    'neutral_site': 'Neutral site', 'rest_difference': 'Rest advantage',
    'oa_offense_difference': 'Opp-adjusted offense', 'oa_defense_difference': 'Opp-adjusted defense',
    'tier_gap': 'Conference tier gap',
}


# ------------------------------------------------------------------ scoring
def load_games(data_dir, season):
    for f in glob.glob(str(data_dir / 'raw' / '*.json')):
        d = json.load(open(f))
        if d['request']['endpoint'] == '/games' and d['request']['params'].get('year') == season \
                and d['request']['params'].get('seasonType', 'regular') == 'regular':
            return d['data']
    raise SystemExit(f'No cached /games response for {season} in {data_dir}/raw -- run saif_pull_all.py first.')


def eligible_games(schedule, week):
    out = []
    for g in schedule:
        if g.get('completed') is not True or g.get('week', 999) >= week:
            continue
        if g.get('homeClassification') != 'fbs' or g.get('awayClassification') != 'fbs':
            continue
        if g.get('homePoints') is None or g.get('awayPoints') is None:
            continue
        out.append(g)
    return out


def ridge_coef(X, y, alpha):
    """Ridge with an unpenalised intercept, closed form (same result as sklearn's
    Ridge(alpha, fit_intercept=True, solver='cholesky'); avoids the sklearn dependency,
    whose compiled DLLs some Windows application-control policies block)."""
    Xc = X - X.mean(axis=0)
    yc = y - y.mean()
    return np.linalg.solve(Xc.T @ Xc + alpha * np.eye(X.shape[1]), Xc.T @ yc)


def append_line_history(wk, week, state_dir):
    """Append-only snapshot log: one row per game per build, skipped when the line hasn't changed
    since that game's last logged row. Gives a true open / current / close for CLV."""
    f = state_dir / 'line_history.csv'
    now = pd.Timestamp.now(tz='UTC').strftime('%Y-%m-%dT%H:%M:%SZ')
    cols = ['logged_utc', 'week', 'game_id', 'away_team', 'home_team', 'kickoff_utc',
            'market_spread', 'market_total', 'line_provider']
    snap = pd.DataFrame({
        'logged_utc': now, 'week': week, 'game_id': wk['game_id'], 'away_team': wk['away_team'],
        'home_team': wk['home_team'], 'kickoff_utc': wk['kickoff_utc'],
        'market_spread': wk['market_spread'], 'market_total': wk.get('market_total'),
        'line_provider': wk.get('line_provider')})[cols]
    if f.exists():
        hist = pd.read_csv(f)
        last = hist.sort_values('logged_utc').groupby('game_id').tail(1).set_index('game_id')
        def changed(r):
            if r.game_id not in last.index:
                return True
            l = last.loc[r.game_id]
            same = lambda a, b: (pd.isna(a) and pd.isna(b)) or (not pd.isna(a) and not pd.isna(b) and abs(float(a) - float(b)) < 1e-9)
            return not (same(r.market_spread, l['market_spread']) and same(r.market_total, l['market_total']))
        snap = snap[snap.apply(changed, axis=1)]
        out = pd.concat([hist, snap], ignore_index=True)
    else:
        out = snap
    out.to_csv(f, index=False)
    return len(snap)


def fit_ratings(games):
    teams = sorted({g[s + 'Team'] for g in games for s in ('home', 'away')})
    idx = {t: i for i, t in enumerate(teams)}
    n = len(teams)
    X = np.zeros((len(games) * 2, n * 2 + 1))
    y = np.zeros(len(games) * 2)
    for k, g in enumerate(games):
        h, a = idx[g['homeTeam']], idx[g['awayTeam']]
        loc = 0 if g.get('neutralSite') else .5
        X[2 * k, h] = 1; X[2 * k, n + a] = -1; X[2 * k, -1] = loc; y[2 * k] = g['homePoints']
        X[2 * k + 1, a] = 1; X[2 * k + 1, n + h] = -1; X[2 * k + 1, -1] = -loc; y[2 * k + 1] = g['awayPoints']
    coef = ridge_coef(X, y, RATING_ALPHA)
    return {t: {'offense': float(coef[i]), 'defense': float(coef[n + i])} for t, i in idx.items()}


def score_with_contribs(row, m):
    """Exact linear decomposition; missingness-indicator terms fold into their parent field."""
    x, missing = [], []
    for i, key in enumerate(m['spec']['fields']):
        v = row[key]
        absent = pd.isna(v)
        missing.append(absent)
        x.append(m['imputer_statistics'][i] if absent else float(v))
    x.extend(float(missing[i]) for i in m['imputer_indicator_features'])
    contribs = [(v - mu) / sc * c for v, mu, sc, c in zip(x, m['scaler_mean'], m['scaler_scale'], m['coefficients'])]
    margin = m['intercept'] + sum(contribs)
    n_named = len(m['spec']['fields'])
    named = contribs[:n_named]
    for j, fi in enumerate(m['imputer_indicator_features']):
        named[fi] += contribs[n_named + j]
    return margin, dict(zip(m['spec']['fields'], named))


def score_week(data_dir, season, week):
    ratings = fit_ratings(eligible_games(load_games(data_dir, season), week))
    feat = pd.read_csv(data_dir / 'expanded_features.csv', low_memory=False)
    wk = feat[(feat.season == season) & (feat.week == week)].copy()
    if wk.empty:
        raise SystemExit(f'No rows for season {season} week {week} in expanded_features.csv')
    zero = {'offense': 0., 'defense': 0.}
    wk['oa_offense_difference'] = wk.apply(lambda r: ratings.get(r.home_team, zero)['offense'] - ratings.get(r.away_team, zero)['offense'], axis=1)
    wk['oa_defense_difference'] = wk.apply(lambda r: ratings.get(r.home_team, zero)['defense'] - ratings.get(r.away_team, zero)['defense'], axis=1)

    conf = pd.read_csv(HERE / 'models' / 'cfbd_conferences_2022-2025.csv')
    c25 = conf[conf.season == 2025].set_index('team')['conference'].to_dict()
    P4 = {'ACC', 'Big Ten', 'Big 12', 'SEC'}
    G5 = {'American Athletic', 'Conference USA', 'Mid-American', 'Mountain West', 'Sun Belt'}
    tier = lambda c: 'P4' if c in P4 else 'G5' if c in G5 else 'other'

    def tier_gap(r):
        ht, at = tier(c25.get(r.home_team)), tier(c25.get(r.away_team))
        return 1 if (ht == 'P4' and at == 'G5') else -1 if (ht == 'G5' and at == 'P4') else 0
    wk['tier_gap'] = wk.apply(tier_gap, axis=1)

    alpha = json.load(open(HERE / 'models' / 'fitted_model.json'))
    beta = json.load(open(HERE / 'models' / 'beta_model.json'))
    for name, m, col in (('alpha', alpha, 'independent'), ('beta', beta, 'beta')):
        out = wk.apply(lambda r, m=m: score_with_contribs(r, m), axis=1)
        wk[f'{col}_margin'] = out.apply(lambda t: t[0])
        wk[f'{name}_contribs'] = out.apply(lambda t: t[1])
    wk['independent_fair_spread'] = -wk['independent_margin']
    wk['independent_edge'] = wk['independent_margin'] + wk['market_spread']
    wk['beta_fair_spread'] = -wk['beta_margin']
    wk['beta_edge'] = wk['beta_margin'] + wk['market_spread']
    # games without a CFBD line are kept here: main() fills lines from The Odds API, then drops what is still missing
    wk['kickoff_utc'] = pd.to_datetime(wk['kickoff_utc'], utc=True)
    return wk.sort_values('kickoff_utc').reset_index(drop=True)


# ------------------------------------------------------------------ injuries
NORM = lambda s: re.sub('[^a-z0-9]', '', s.lower())
ALIASES = {'App State': 'Appalachian State', 'Louisiana': 'Louisiana-Lafayette', 'NC State': 'North Carolina State',
           'UL Monroe': 'Louisiana-Monroe', "Hawai'i": 'Hawaii', 'San José State': 'San Jose State',
           'UConn': 'Connecticut'}
PRIORITY = {'Out': 0, 'Doubtful': 1, 'Questionable': 2, 'Probable': 3}


def load_injuries(data_dir, team_names):
    base = data_dir / 'sportsdataio' / 'raw'
    if not (base / 'injured_players.json').exists():
        return None
    teams = json.load(open(base / 'teams.json'))['data']
    wrapper = json.load(open(base / 'injured_players.json'))
    cross, unmatched = {}, []
    for name in team_names:
        tn = NORM(ALIASES.get(name, name))
        hit = [t for t in teams if tn in [NORM(t.get(k) or '') for k in ('School', 'ShortDisplayName', 'Key', 'Name')]]
        if len(hit) == 1:
            cross[name] = hit[0]['TeamID']
        else:
            unmatched.append(name)
    if unmatched:
        print('Injury crosswalk unmatched (add to ALIASES):', unmatched)
    stamp = datetime.fromisoformat(wrapper['retrieved_at_utc'].replace('Z', '+00:00')).astimezone(ZoneInfo('America/New_York'))
    return {'players': wrapper['data'], 'cross': cross, 'label': stamp.strftime('%b %d, %Y · ') + str(int(stamp.strftime('%I'))) + stamp.strftime(':%M %p ET')}


def injury_block(inj, team):
    tid = inj['cross'].get(team)
    people = sorted([p for p in inj['players'] if p['TeamID'] == tid],
                    key=lambda p: (p['Position'] != 'QB', PRIORITY.get(p['InjuryStatus'], 9), p['LastName'], p['FirstName'])) if tid else []
    s = f'<section class="injury-team"><h3>{e(team)} · {len(people)} listed</h3>'
    if not people:
        s += '<p class="note">No availability reports listed in this snapshot. This does not confirm a healthy roster.</p>'
    for p in people:
        s += (f'<div class="injury-player"><div><b>{e(p["FirstName"])} {e(p["LastName"])}</b> · {e(p["Position"])} '
              f'<span class="injury-status">{e(p["InjuryStatus"])}</span></div>')
        if p.get('InjuryBodyPart'):
            s += f'<p>{e(p["InjuryBodyPart"])}</p>'
        if p.get('InjuryNotes'):
            s += f'<p class="injury-time">{e(p["InjuryNotes"])}</p>'
        s += '</div>'
    return s + '</section>', len(people)


# ------------------------------------------------------------------ html
def edge_class(x):
    """x = SAIF (shrunk) edge."""
    return 'edge-strong' if abs(x) >= 1.5 else 'edge-mid' if abs(x) >= PLAY_MIN else 'edge-weak'


def contrib_rows(contribs, home, away, max_rows=8):
    items = sorted([kv for kv in contribs.items() if kv[0] in FEATURE_LABELS], key=lambda kv: -abs(kv[1]))[:max_rows]
    if not items:
        return ''
    peak = max(abs(v) for _, v in items) or 1e-9
    rows = []
    for key, val in items:
        pct = min(abs(val) / peak * 50, 50)
        team, cls = (home, 'home') if val > 0 else (away, 'away')
        fill = (f'<div class="contrib-fill home" style="left:50%;width:{pct:.1f}%"></div>' if val > 0
                else f'<div class="contrib-fill away" style="right:50%;width:{pct:.1f}%"></div>')
        rows.append(f'<div class="contrib-row"><span class="contrib-label">{e(FEATURE_LABELS[key])}</span>'
                    f'<div class="contrib-track"><div class="contrib-mid"></div>{fill}</div>'
                    f'<span class="contrib-val {cls}">{fmt(val)} &rarr; {e(team)}</span></div>')
    return ''.join(rows)


# Everything a reader sees is written as a bet: team + signed number, favorite with a minus.
# market_spread / *_fair_spread are HOME-relative sportsbook spreads (negative = home favored);
# *_edge = model margin + market spread (positive = take the home side at the market number).
# SAIF edge = SHRINK_K x Alpha edge; a play is |SAIF edge| >= PLAY_MIN at the locked entry line (saif_policy.py).


def sgn(x):
    return 'PK' if abs(x) < .05 else ('+' if x > 0 else '−') + f'{abs(x):.1f}'


def bet_line(spread, home, away):
    """Home-relative spread -> 'Favorite −3.0' (or Pick'em)."""
    if pd.isna(spread):
        return '—'
    if abs(spread) < .05:
        return "Pick'em"
    return f'{e(home)}&nbsp;{sgn(spread)}' if spread < 0 else f'{e(away)}&nbsp;{sgn(-spread)}'


def fmt_et(ts):
    t = pd.Timestamp(ts).tz_convert('America/New_York')
    return f"{t.strftime('%a')} {t.strftime('%I:%M %p').lstrip('0')}"


def saif_tile(r):
    """The pick of record: decided once, at the locked entry line."""
    locked = pd.notna(getattr(r, 'entry_spread_home', np.nan))
    if locked:
        se, home_pick = r.entry_saif_edge, r.entry_saif_edge > 0
        entry = r.entry_spread_home
        num = entry if home_pick else -entry
        team = r.home_team if home_pick else r.away_team
        tp = getattr(r, 'entry_ticket_point', np.nan)
        if bool(r.entry_play) and pd.notna(tp):
            # the paper ticket: an observed FanDuel/DraftKings/BetRivers quote for the pick side
            pick = f'<span class="pick {edge_class(se)}">{e(team)} <span class="nw">{sgn(float(tp))}</span></span>'
            pr = r.entry_ticket_price
            prs = '' if pd.isna(pr) else f' ({int(pr):+d})'
            pick += f'<div class="bestbook">Ticket: {e(str(r.entry_ticket_book))}{prs}</div>'
        elif bool(r.entry_play):
            pick = (f'<span class="noplay">Signal only: {e(team)} {sgn(num)}</span>'
                    '<div class="bestbook">No fresh FanDuel/DraftKings/BetRivers quote in the price band at entry</div>')
        elif isinstance(getattr(r, 'entry_skip', ''), str) and r.entry_skip:
            pick = f'<span class="noplay">Skipped: {e(r.entry_skip)}</span>'
        else:
            lo, hi = TRACKED_BANDS['band_1p5_3']
            raw_at_entry = getattr(r, 'entry_raw_edge', se / SHRINK_K)
            if lo <= abs(raw_at_entry) < hi:
                p4 = is_p4_conf_game(getattr(r, 'home_conference', None), getattr(r, 'away_conference', None))
                label = 'Tracked band 1.5&ndash;3 &middot; P4 conference (paper)' if p4 else 'Tracked band 1.5&ndash;3 (paper)'
                pick = (f'<span class="noplay">No play</span>'
                        f'<div class="bestbook">{label}: <b>{e(team)} {sgn(num)}</b></div>')
            else:
                pick = '<span class="noplay">No play</span>'
        now = '' if abs(r.market_spread - entry) < .25 else f' &middot; now {bet_line(r.market_spread, r.home_team, r.away_team)}'
        sub2 = f'<div class="msub entry">Entry {bet_line(entry, r.home_team, r.away_team)}, locked {fmt_et(r.entry_locked_utc)}{now}</div>'
    else:
        se = SHRINK_K * r.independent_edge
        pick = '<span class="noplay">Awaiting entry line</span>'
        sub2 = ''
    return (f'<div class="mtile"><div class="mlabel">SAIF</div>{pick}'
            f'<div class="msub">Alpha model <b>{bet_line(r.independent_fair_spread, r.home_team, r.away_team)}</b> '
            f'<span class="edge nw"><span class="dot">&middot; </span>Edge {abs(se):.1f}</span></div>{sub2}</div>')


def shadow_tile(r):
    """Gamma (headline) and Beta: logged and graded, never a play."""
    se = SHRINK_K * r.beta_edge
    beta = (f'<div class="msub">Beta <b>{bet_line(r.beta_fair_spread, r.home_team, r.away_team)}</b> '
            f'<span class="edge nw"><span class="dot">&middot; </span>Edge {abs(se):.1f}</span></div>')
    gm = getattr(r, 'gamma_margin', np.nan)
    if pd.isna(gm):
        return (f'<div class="mtile shadow"><div class="mlabel">Gamma &middot; shadow</div>'
                f'<span class="noplay">No Gamma number</span>{beta}</div>')
    ge = gm + r.market_spread                    # >0: Gamma likes the home side at the current line
    team = r.home_team if ge > 0 else r.away_team
    num = r.market_spread if ge > 0 else -r.market_spread
    return (f'<div class="mtile shadow gamma"><div class="mlabel">Gamma &middot; shadow</div>'
            f'<span class="gpick">{e(team)} <span class="nw">{sgn(num)}</span></span>'
            f'<div class="msub">Model <b>{bet_line(-gm, r.home_team, r.away_team)}</b> '
            f'<span class="edge nw"><span class="dot">&middot; </span>Edge {abs(SHRINK_K * ge):.1f}</span></div>{beta}</div>')


def qb_news_after_entry(r):
    """QB1 ruled out AFTER the entry locked, on the side we picked: the bet stands (no hindsight voids)."""
    ep = getattr(r, 'entry_play', False)
    if not (isinstance(ep, (bool, np.bool_)) and bool(ep)):
        return False
    side = 'home' if r.entry_saif_edge > 0 else 'away'
    now = getattr(r, f'qb_{side}_flag', None)
    then = getattr(r, f'entry_qb_{side}_at_entry', None)
    return now == 'STALE' and then != 'STALE'


def qb_block(r):
    notes = []
    for side, team in (('home', r.home_team), ('away', r.away_team)):
        fl, tx = getattr(r, f'qb_{side}_flag', None), getattr(r, f'qb_{side}_note', '')
        if isinstance(fl, str) and fl:
            notes.append((fl, team, tx))
    if not notes:
        return '', ''
    out = ''
    mute = ''
    for fl, team, tx in notes:
        cls = {'STALE': 'qb-stale', 'PRICED': 'qb-info', 'WATCH': 'qb-info'}[fl]
        out += f'<p class="qbflag {cls}"><b>{e(team)}:</b> {e(tx)}.</p>'
    for side in ('home', 'away'):
        if getattr(r, f'qb_{side}_flag', None) == 'STALE':
            ref = getattr(r, 'entry_saif_edge', np.nan)
            fav_home = (ref if pd.notna(ref) else r.independent_edge) > 0
            if fav_home == (side == 'home'):
                mute = 'NO PLAY &mdash; pick is on the team missing QB1; the model can\'t see it'
            else:
                mute = mute or 'Note: shown edge is biased toward the opponent (QB1 absence not in models)'
    return out, mute


def build_card(r, inj):
    t = pd.Timestamp(r.kickoff_utc).tz_convert('America/New_York')
    day = t.strftime('%A')
    ae = r.independent_edge
    se = r.entry_saif_edge if pd.notna(getattr(r, 'entry_saif_edge', np.nan)) else SHRINK_K * ae
    gm_ = getattr(r, 'gamma_margin', np.nan)
    gq = (getattr(r, 'qb_home_flag', None) if pd.notna(gm_) and gm_ + r.market_spread > 0 else getattr(r, 'qb_away_flag', None))
    gtier, ggap, gmove = gamma_pick(gm_, r.market_spread, ae, getattr(r, 'entry_spread_home', np.nan), gq)
    gattr = ''
    if gtier:
        gteam = r.home_team if ggap > 0 else r.away_team
        gnum = r.market_spread if ggap > 0 else -r.market_spread
        gattr = (f' data-gtier="{gtier}" data-gpick="{e(gteam)} {sgn(gnum)}" data-gedge="{abs(ggap):.1f}"'
                 f' data-gmove="{gmove:+.1f}"')
    rae = getattr(r, 'entry_raw_edge', np.nan)
    raw_abs = abs(rae) if pd.notna(rae) else abs(se) / SHRINK_K   # |raw Alpha edge| at the entry line (or current, before lock)
    blo, bhi = TRACKED_BANDS['band_1p5_3']
    if pd.notna(rae) and blo <= abs(rae) < bhi and pd.notna(getattr(r, 'entry_spread_home', np.nan)):
        bh = rae > 0
        bteam = r.home_team if bh else r.away_team
        bent = r.entry_spread_home if bh else -r.entry_spread_home
        bnow = r.market_spread if bh else -r.market_spread
        gmb = getattr(r, 'gamma_margin', np.nan)
        bga = '1' if pd.notna(gmb) and ((gmb + r.market_spread > 0) == bh) else '0'
        gattr += (f' data-bpick="{e(bteam)} {sgn(bent)}" data-bnow="{sgn(bnow)}" data-bga="{bga}"')
    tg = '' if r.tier_gap == 0 else ('<span class="tiertag">P4 vs G5</span>' if r.tier_gap == 1 else '<span class="tiertag">G5 vs P4</span>')
    neutral = bool(getattr(r, 'neutral_site', False))
    inj_html = ''
    if inj:
        hb, hn = injury_block(inj, r.home_team)
        ab, an = injury_block(inj, r.away_team)
        inj_html = f'<details class="injuries"><summary>Injuries &amp; availability ({hn + an} listed)</summary>{hb}{ab}</details>'
    qb_html, qb_mute = qb_block(r)
    qb_banner = ('<p class="qbflag qb-stale">News after entry: QB1 now out on our side. The bet stands as entered '
                 '(graded at the locked ticket); the model cannot see QB changes.</p>') if qb_news_after_entry(r) else ''
    final = ''
    if pd.notna(getattr(r, 'actual_margin', np.nan)):
        final = f'<span class="finaltag">Final: {e(r.home_team if r.actual_margin > 0 else r.away_team)} by {abs(r.actual_margin):.0f}</span>'
    prev = getattr(r, 'prev_spread', np.nan)
    moved = (f' <span class="movetag">(was {bet_line(prev, r.home_team, r.away_team)})</span>'
             if pd.notna(prev) and abs(prev - r.market_spread) >= .25 else '')
    when = f"{t.strftime('%a, %b')} {t.day} &middot; {t.strftime('%I:%M %p').lstrip('0')} ET"
    return f'''<article class="game{' done' if final else ''}" data-done="{1 if final else 0}" data-search="{e((r.home_team + ' ' + r.away_team).lower())}" data-day="{day}" data-side="{'home' if ae > 0 else 'away'}" data-edge="{abs(se):.2f}" data-raw="{raw_abs:.2f}" data-p4c="{1 if is_p4_conf_game(getattr(r, 'home_conference', None), getattr(r, 'away_conference', None)) else 0}"{gattr} data-time="{t.timestamp()}">
 <div class="meta"><span>{when}</span>{' <span>Neutral site</span>' if neutral else ''}{tg}{final}</div>
 <h2>{e(r.away_team)} <small>{'vs.' if neutral else 'at'}</small> {e(r.home_team)}</h2>
 <p class="line"><span class="lbl">Line</span> <b>{bet_line(r.market_spread, r.home_team, r.away_team)}</b>{moved}</p>
 {qb_banner}<div class="models">{saif_tile(r)}{shadow_tile(r)}</div>
<details class="contrib"><summary>Where the margin comes from</summary>
 <p class="contrib-sub">Alpha</p>{contrib_rows(r.alpha_contribs, r.home_team, r.away_team)}
 <p class="contrib-sub">Beta</p>{contrib_rows(r.beta_contribs, r.home_team, r.away_team)}
 <p class="contrib-note">Exact linear decomposition of each model's own prediction &mdash; intercept + each feature's standardized value &times; its fitted coefficient. Bars run from the center: right/gold favors {e(r.home_team)} (home), left/blue favors {e(r.away_team)} (away).</p>
</details>{qb_html}{inj_html}
</article>'''


def build_page(wk, week, season, inj):
    template = (HERE / 'assets' / 'page_template.html').read_text(encoding='utf-8')
    logo = (HERE / 'assets' / 'logo_tag.txt').read_text(encoding='utf-8').strip()
    summary = json.load(open(HERE / 'models' / 'summary.json'))
    rows_html = ''.join(f'<tr><td>{e(b["sample"])}</td><td>{e(b["difference_bucket"])}</td><td>{b["wins"]}&ndash;{b["losses"]}&ndash;{b["pushes"]}</td><td>{b["win_rate"]:.1%}</td></tr>' for b in summary['buckets'])
    buckets = ('<table><thead><tr><th>Sample</th><th>Difference &middot; pts</th><th>W&ndash;L&ndash;P</th>'
               '<th>ATS &middot; excludes pushes (Alpha)</th></tr></thead><tbody>' + rows_html + '</tbody></table>')
    et = wk.kickoff_utc.dt.tz_convert('America/New_York')
    span = f"{et.min().strftime('%B')} {et.min().day}&ndash;{et.max().day}, {season}" if et.min().month == et.max().month \
        else f"{et.min().strftime('%B')} {et.min().day} &ndash; {et.max().strftime('%B')} {et.max().day}, {season}"
    n_tier = int((wk.tier_gap != 0).sum())
    if inj:
        inj_note = (f'<p class="note"><b>Availability snapshot: {inj["label"]}.</b> Open "Injuries &amp; availability" on each game for player reports. '
                    'This is a saved snapshot, not live data; no injury adjustments have been applied to either model.</p>')
    else:
        inj_note = '<p class="note"><b>No injury snapshot this week.</b> Check each team\'s current injury report manually before betting.</p>'
    cards = ''.join(build_card(r, inj) for r in wk.itertuples())
    n_cons = int(wk['line_provider'].fillna('').astype(str).str.startswith('Consensus').sum()) if 'line_provider' in wk else 0
    asof = wk['lines_asof'].dropna().iloc[0] if 'lines_asof' in wk and wk['lines_asof'].notna().any() else None
    if n_cons and asof:
        ts = pd.Timestamp(asof).tz_convert('America/New_York')
        lines_note = (f'<b>Lines</b> as of {ts.strftime("%a %b")} {ts.day}, {ts.strftime("%I:%M %p").lstrip("0")} ET &mdash; '
                      f'consensus across US sportsbooks for {n_cons} of {len(wk)} games (The Odds API), CollegeFootballData for the rest. '
                      'Lines move; check your book before betting.')
    else:
        lines_note = '<b>Lines</b> from CollegeFootballData at the time of the pull. Lines move; check your book before betting.'
    repl = {'{{LOGO}}': logo, '{{WEEK}}': str(week), '{{SEASON}}': str(season), '{{SPAN}}': span, '{{N_GAMES}}': str(len(wk)),
            '{{N_TIER}}': str(n_tier), '{{INJ_NOTE}}': inj_note, '{{BUCKETS}}': buckets,
            '{{THROUGH_WEEK}}': str(week - 1), '{{CARDS}}': cards, '{{LINES_NOTE}}': lines_note}
    for k, v in repl.items():
        template = template.replace(k, v)
    return template


def attach_conferences(wk, state, week):
    """Current-season conferences from the Gamma features file (CFBD /games); last season's map as a fallback."""
    wk = wk.drop(columns=['home_conference', 'away_conference'], errors='ignore')
    f = state / 'gamma' / f'week{week}_features.csv'
    if f.exists():
        c = pd.read_csv(f, usecols=['id', 'home_conference', 'away_conference']).rename(columns={'id': 'game_id'})
        return wk.merge(c.astype({'game_id': int}), on='game_id', how='left')
    from grade_week import conf_map
    m = conf_map()
    wk['home_conference'] = wk.home_team.map(m)
    wk['away_conference'] = wk.away_team.map(m)
    return wk


def attach_entries(wk, state):
    from saif_policy import load_entries
    from saif_policy import orient_entries
    ent = orient_entries(load_entries(state), wk)
    cols = {'entry_spread_home': 'entry_spread_home', 'locked_utc': 'entry_locked_utc', 'saif_edge': 'entry_saif_edge',
            'play': 'entry_play', 'pick': 'entry_pick', 'best_home_spread': 'entry_best_home',
            'best_away_spread': 'entry_best_away', 'best_home_books': 'entry_best_home_books',
            'best_away_books': 'entry_best_away_books', 'skip_reason': 'entry_skip', 'ticket_book': 'entry_ticket_book',
            'ticket_point': 'entry_ticket_point', 'ticket_price': 'entry_ticket_price',
            'raw_edge': 'entry_raw_edge', 'qb_home_flag_at_entry': 'entry_qb_home_at_entry', 'qb_away_flag_at_entry': 'entry_qb_away_at_entry'}
    wk = wk.drop(columns=[c for c in cols.values() if c in wk], errors='ignore')
    if not len(ent):
        for c in cols.values():
            wk[c] = np.nan
        return wk
    ent = ent.reindex(columns=['game_id'] + list(cols)).rename(columns=cols)
    ent['game_id'] = ent['game_id'].astype(int)
    ent['entry_play'] = ent['entry_play'].astype(str).str.lower().eq('true')
    wk['game_id'] = wk['game_id'].astype(int)
    return wk.merge(ent, on='game_id', how='left')


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--week', type=int, required=True)
    ap.add_argument('--season', type=int, default=2026)
    ap.add_argument('--out', default='docs')
    a = ap.parse_args()
    data_dir = HERE / f'cfb_fullseason_data_{a.season}'
    wk = score_week(data_dir, a.season, a.week)
    from odds_lines import apply_odds_lines
    wk = apply_odds_lines(wk, data_dir)   # Odds API consensus where available, CFBD otherwise
    wk = wk[wk.market_spread.notna()].copy().reset_index(drop=True)
    if wk.empty:
        raise SystemExit(f'Week {a.week}: no game has a line from CFBD or The Odds API yet. '
                         f'Run saif_pull_all.py first (this data folder may be from an older pull).')
    names = sorted(set(wk.home_team) | set(wk.away_team))
    inj = load_injuries(data_dir, names)
    from qb_flags import flag_board
    wk, have_box = flag_board(wk, data_dir / 'qb_box', a.season, a.week, inj)
    print(f'QB1 flags: {int(wk.qb_home_flag.notna().sum() + wk.qb_away_flag.notna().sum())} team flags' + ('' if have_box else ' (no qb_box data yet -- run saif_pull_all.py)'))
    out = HERE / a.out
    out.mkdir(parents=True, exist_ok=True)
    state = HERE / 'state'
    state.mkdir(exist_ok=True)
    prev_pkl = state / f'week{a.week}_scored.pkl'
    if prev_pkl.exists():  # earlier build of this week: remember its lines so moves show on the cards
        prev = pd.read_pickle(prev_pkl)
        # keep the FIRST line this tool saw for the game, so repeated rebuilds don't erase the move
        prev['prev_spread'] = prev['prev_spread'].fillna(prev['market_spread']) if 'prev_spread' in prev else prev['market_spread']
        prev['prev_provider'] = prev['line_provider'] if 'line_provider' in prev else None
        prev = prev[['home_team', 'away_team', 'prev_spread', 'prev_provider']]
        wk = wk.merge(prev, on=['home_team', 'away_team'], how='left')
        is_cons = lambda s: s.fillna('').astype(str).str.startswith('Consensus')
        switched = is_cons(wk['line_provider']) & ~is_cons(wk['prev_provider'])
        wk.loc[switched, 'prev_spread'] = np.nan   # source changed (CFBD -> consensus): start line moves fresh
        wk = wk.drop(columns='prev_provider')
    wk = attach_conferences(wk, state, a.week)
    gf = state / 'gamma' / f'week{a.week}_scored.csv'      # Gamma shadow (cfb_phase2/gamma.py), optional
    wk = wk.drop(columns=['gamma_margin', 'gamma_built_utc'], errors='ignore')
    if gf.exists():
        g = pd.read_csv(gf)[['game_id', 'gamma_margin', 'built_utc']].rename(columns={'built_utc': 'gamma_built_utc'})
        wk = wk.merge(g.astype({'game_id': int}), on='game_id', how='left')
    else:
        wk['gamma_margin'], wk['gamma_built_utc'] = np.nan, None
    _, n_locked = lock_entries(wk, a.week, state)   # pick of record, decided once at the first consensus line
    wk = attach_entries(wk, state)
    wk.to_pickle(prev_pkl)
    n_logged = append_line_history(wk, a.week, state)
    (out / 'index.html').write_text(build_page(wk, a.week, a.season, inj), encoding='utf-8')
    n_plays = int(wk['entry_play'].fillna(False).astype(bool).sum())
    print(f'SAIF entries: {n_locked} newly locked; {n_plays} plays this week (|edge| >= {PLAY_MIN} after x{SHRINK_K} shrink)')
    print(f'Line history: {n_logged} new line snapshots logged -> {state / "line_history.csv"}')
    print(f'Week {a.week}: {len(wk)} games scored -> {out / "index.html"} (injuries: {"yes" if inj else "none"})')


if __name__ == '__main__':
    main()
