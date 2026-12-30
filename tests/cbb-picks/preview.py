"""Exercise the page in Chrome using a local origin, synthetic transport and a fixed clock.
Run from repository root with Playwright available: python tests/cbb-picks/preview.py [output dir].
"""
import copy
import csv
import io
import re
from functools import partial
import json
from http.server import ThreadingHTTPServer, SimpleHTTPRequestHandler
from pathlib import Path
import shutil
import sys
from threading import Thread
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[2]
OUT = Path(sys.argv[1]) if len(sys.argv) > 1 else Path('/tmp/saif-picks-preview')
OUT.mkdir(parents=True, exist_ok=True)
SYNTHETIC_ID = 'intentional_test_sheet_v1'
FEED = re.compile(r'^https://docs\.google\.com/spreadsheets/d/' + SYNTHETIC_ID + r'/gviz/tq\?')
CONFIG = (ROOT/'docs/cbb-picks/sheet-feed.mjs').read_text()
BASE_FIXTURE = json.loads(Path(__file__).with_name('synthetic-slate.json').read_text())
server = ThreadingHTTPServer(('127.0.0.1', 0), partial(SimpleHTTPRequestHandler, directory=ROOT/'docs'))
thread = Thread(target=server.serve_forever, daemon=True)
thread.start()
errors = []
with sync_playwright() as p:
    chrome = shutil.which('google-chrome') or shutil.which('chromium')
    browser = p.chromium.launch(executable_path=chrome, args=['--no-sandbox'])
    origin = f'http://127.0.0.1:{server.server_port}'
    variants = [('desktop', 1200, 1000, '2027-01-08T13:00:00Z','PICKS'),
                ('mobile', 390, 844, '2027-01-08T13:00:00Z','PICKS'),
                ('narrow', 320, 800, '2027-01-08T13:00:00Z','PICKS'),
                ('pass', 390, 844, '2027-01-08T13:00:00Z','PASS'),
                ('no-slate', 390, 844, '2027-01-08T13:00:00Z','NO_SLATE'),
                ('failure', 390, 844, '2027-01-08T13:00:00Z','RUN_FAILURE'),
                ('stale', 390, 844, '2027-01-09T13:00:00Z','PICKS'),
                ('prelaunch', 390, 844, '2026-12-31T13:00:00Z','PICKS')]
    states = {'desktop':'Entry prices captured','mobile':'Entry prices captured','narrow':'Entry prices captured',
              'pass':'no pick qualified','no-slate':'showed no games','failure':'could not be verified',
              'stale':"No verified feed for today",'prelaunch':'The evaluation opens'}
    for label, width, height, now, status in variants:
        feed = copy.deepcopy(BASE_FIXTURE)
        feed['status'] = status
        if status != 'PICKS': feed['picks'] = []
        if status in ('RUN_FAILURE','NO_SLATE'): feed['archiveAt'] = None
        page = browser.new_page(viewport={'width':width,'height':height})
        page.on('pageerror', lambda e: errors.append(str(e)))
        page.clock.set_fixed_time(__import__('datetime').datetime.fromisoformat(now.replace('Z','+00:00')))
        served = []
        def fulfill(r):
            served.append(True)
            csv_text = io.StringIO()
            csv.writer(csv_text, quoting=csv.QUOTE_ALL).writerow([json.dumps(feed, ensure_ascii=False)])
            assert 'sheet=Feed&range=A1&headers=0&tqx=out%3Acsv' in r.request.url
            r.fulfill(body=csv_text.getvalue(), content_type='text/csv; charset=utf-8',
                      headers={'access-control-allow-origin':'*'})
        page.route(re.compile(r'/cbb-picks/sheet-feed\.mjs$'),
                   lambda r: r.fulfill(body=re.sub(r"FEED_SHEET_ID = '[^']*'", f"FEED_SHEET_ID = '{SYNTHETIC_ID}'", CONFIG),
                                       content_type='text/javascript; charset=utf-8'))
        page.route(FEED,fulfill)
        page.goto(origin+'/cbb-picks/', wait_until='networkidle')
        assert states[label] in page.locator('#slate-status').inner_text(), label
        assert page.locator('#picks li').count() == (2 if label in ('desktop','mobile','narrow') else 0), label
        assert page.evaluate('document.documentElement.scrollWidth <= innerWidth'), label
        if label == 'prelaunch': assert not served
        else: assert page.locator('#record-wlp').inner_text() == '8–6–1', label
        if label in ('desktop','mobile','stale'): page.screenshot(path=OUT/f'saif-picks-{label}.png', full_page=True)
        page.close()
    browser.close()
server.shutdown()
assert not errors, errors
print(f'Chrome verified {len(variants)} states; synthetic screenshots in {OUT}')
