"""A service that already aired says so on its sheet (Dec 3 review: Part 6 said it was waiting for a later date).
Real browser against the built app, API faked. Run after `npm run build`:  python tests/test_aired.py [screenshot_dir]"""

import json, os, subprocess, sys, time, urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
SHOTS = Path(sys.argv[1]) if len(sys.argv) > 1 else None
CHROME = os.environ.get('CHROME') or '/opt/pw-browsers/chromium'
PORT = 17921
at = lambda d: (datetime.now(timezone.utc) + timedelta(days=d)).isoformat()
REV = {'rev': 3, 'body': 'Tuesday Bible Study (LIVE)', 'title': 'Walking In The Spirit Part 6', 'approved': True, 'author_kind': 'person', 'created_at': at(-3), 'author_name': 'Ana',
       'approved_by': 1, 'approved_at': at(-3), 'data': {}, 'media_id': None, 'thumbnail_id': None, 'upcoming_thumbnail_mode': 'leave_unchanged', 'replay_thumbnail_id': None}
CONTENT = [{'id': 7, 'title': 'Walking In The Spirit Part 6', 'kind': 'broadcast', 'media_id': 5, 'series_id': 3, 'created_at': at(-9), 'latest_rev': 3, 'latest_approved_rev': 3,
            'archived_at': None, 'revisions': [REV], 'plan': None, 'content_plan': None,
            'airs': {'state': 'aired', 'status': 'published', 'at': at(-1), 'entry_id': 15, 'rev': 3, 'series': 'Bible Study', 'destinations': [1, 2]}}]
ENTRIES = [{'id': 15, 'content_id': 7, 'rev': 3, 'scheduled_at': at(-1), 'destinations': [1, 2], 'status': 'published', 'note': None, 'acknowledged_at': None, 'live': True,
            'deliveries': [{'channel_id': 1, 'status': 'sent', 'sent_at': at(-1), 'url': None, 'error': None}]}]


def handle(route, req):
    path = req.url.split('?')[0]
    if path.endswith('/api/auth/me'):
        body = {'email': 'a@b.c', 'name': 'Ana', 'role': 'owner', 'org': {'id': 1, 'slug': 'o', 'name': 'Grace Chapel', 'timezone': 'America/New_York', 'church': {'service_name': 'Sunday service', 'service_day': 6, 'service_time': '11:00', 'study_name': 'Bible Study', 'study_day': 2, 'study_time': '19:30', 'speaker': '', 'default_privacy': 'public', 'saved': True}},
                'permissions': ['content.write', 'content.approve', 'schedule.edit', 'library.write']}
    elif path.endswith('/api/content'): body = CONTENT
    elif path.endswith('/api/content/7/cinematic'): body = {'possible': False}
    elif '/api/content/' in path and path.rsplit('/', 1)[1].isdigit(): body = CONTENT[0]
    elif path.endswith('/api/calendar'): body = ENTRIES
    elif '/api/broadcasts/' in path:
        body = {'id': 13, 'entry_id': 15, 'status': 'completed', 'privacy': 'public', 'duration_s': 4648, 'note': None, 'publish_at': at(-1), 'started_at': at(-1), 'ended_at': at(-1), 'reason': 'finished',
                'checking': False, 'checks': {}, 'destinations': [{'channel_id': 1, 'channel': 'Church YouTube', 'status': 'ended', 'watch_url': None, 'error': None, 'live': None, 'outcome': 'ended', 'summary': '', 'drops': 0, 'off_air_s': 0}]}
    elif path.endswith('/api/channels'): body = []
    elif path.endswith('/api/series'): body = []
    elif path.endswith('/api/getstarted'): body = {'steps': [], 'done': 0, 'total': 0}
    elif path.endswith(('/api/library', '/api/alerts', '/api/bin', '/api/plans', '/api/designs', '/api/postplan/services', '/api/jobs')): body = []
    else: body = {'feeds': [], 'keys': [], 'missed': [], 'schedules': [], 'items': [], 'alerts': [], 'kinds': [], 'state': 'none', 'groups': [], 'last': None}
    route.fulfill(status=200, content_type='application/json', body=json.dumps(body))


srv = subprocess.Popen(['./node_modules/.bin/vite', 'preview', '--host', '127.0.0.1', '--port', str(PORT), '--strictPort'], cwd=ROOT, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
try:
    for _ in range(100):
        try: urllib.request.urlopen(f'http://127.0.0.1:{PORT}/', timeout=.3); break
        except Exception: time.sleep(.1)
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=CHROME if os.path.exists(CHROME) else None, headless=True)
        for name, vp, scheme in (('phone', {'width': 390, 'height': 844}, 'light'), ('phone', {'width': 390, 'height': 844}, 'dark'), ('desktop', {'width': 1280, 'height': 900}, 'light')):
            ctx = browser.new_context(viewport=vp, device_scale_factor=2, color_scheme=scheme)
            page = ctx.new_page(); page.set_default_timeout(6000); page.route('**/api/**', handle)
            errs = []; page.on('pageerror', lambda e: errs.append(str(e)[:400]))
            page.goto(f'http://127.0.0.1:{PORT}/'); page.wait_for_timeout(1500)
            assert not errs, errs
            if not page.locator('.sheet').count():
                page.locator('nav.nav').get_by_role('button', name='Posts').first.click(); page.wait_for_timeout(600)
                page.get_by_text('Walking In The Spirit Part 6').first.click()
            page.get_by_role('button', name='See what happened').wait_for()
            txt = page.locator('main').inner_text()
            assert 'Aired' in txt and 'See what happened' in txt and 'Taking its date' not in txt, txt[:800]
            assert page.evaluate('document.documentElement.scrollWidth <= window.innerWidth')
            assert not errs, errs
            if SHOTS: page.locator('.notice', has_text='Aired').first.scroll_into_view_if_needed(); page.wait_for_timeout(300); page.screenshot(path=str(SHOTS / f'aired-{name}-{scheme}.png'))
            ctx.close()
        browser.close()
    print('ok')
finally:
    srv.terminate()
