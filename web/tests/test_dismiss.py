"""Clearing finished problems from Home's Needs you, in a real browser against the built app (API faked).
Run after `npm run build`:  python tests/test_dismiss.py [screenshot_dir]"""
import json, os, subprocess, sys, time, urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
SHOTS = Path(sys.argv[1]) if len(sys.argv) > 1 else None
CHROME = os.environ.get('CHROME') or '/opt/pw-browsers/chromium'
PORT = 17895
PERMS = ['content.approve', 'schedule.edit', 'library.write', 'channels.manage']
iso = lambda d: (datetime.now(timezone.utc) - timedelta(days=d)).isoformat()
D = lambda st, err=None: [{'channel_id': 1, 'status': st, 'url': None, 'error': err, 'attempts': 1, 'sent_at': None}]
ENTRIES = [
    {'id': 1, 'content_id': 1, 'rev': 2, 'scheduled_at': iso(1), 'destinations': [1], 'status': 'failed', 'note': "Couldn't close the event: Facebook: An unexpected error has occurred.", 'acknowledged_at': None, 'live': True, 'deliveries': D('failed')},
    {'id': 2, 'content_id': 2, 'rev': 1, 'scheduled_at': iso(2), 'destinations': [1], 'status': 'partial', 'note': 'Facebook refused: profile too new.', 'acknowledged_at': None, 'live': False, 'deliveries': D('failed', 'refused')},
    {'id': 3, 'content_id': 3, 'rev': 1, 'scheduled_at': iso(40), 'destinations': [1], 'status': 'failed', 'note': 'Old rehearsal.', 'acknowledged_at': None, 'live': False, 'deliveries': D('failed')},
]
REV = lambda: [{'rev': 1, 'body': 'b', 'approved': True, 'author_kind': 'person', 'created_at': iso(30), 'author_name': 'Ana', 'approved_by': 1, 'data': {}, 'media_id': None, 'thumbnail_id': None}]
CONTENT = [{'id': i, 'title': t, 'kind': 'broadcast' if i == 1 else 'post', 'media_id': None, 'series_id': None, 'created_at': iso(30), 'latest_rev': 1, 'revisions': REV(), 'latest_approved_rev': 1, 'archived_at': None} for i, t in ((1, 'Stream intro (Facebook live test)'), (2, 'Instagram rehearsal'), (3, 'Old rehearsal'))]

def handle(route):
    req = route.request; path = req.url.split('?')[0]
    if path.endswith('/api/auth/me'): body = {'email': 'a@b.c', 'name': 'Ana', 'role': 'owner', 'org': {'id': 1, 'slug': 'o', 'name': 'Grace Chapel', 'timezone': 'America/New_York', 'church': {'service_name': 'Weekly service', 'service_day': 6, 'service_time': '11:00', 'study_name': 'Study', 'study_day': 2, 'study_time': '19:00', 'speaker': '', 'default_privacy': 'public', 'saved': False}}, 'permissions': PERMS}
    elif path.endswith('/acknowledge'):
        eid = int(path.split('/')[-2]); undo = json.loads(req.post_data or '{}').get('undo')
        e = next(x for x in ENTRIES if x['id'] == eid); e['acknowledged_at'] = None if undo else iso(0); body = e
    elif path.endswith('/api/calendar'): body = ENTRIES
    elif path.endswith('/api/content'): body = CONTENT
    elif path.endswith('/api/channels'): body = [{'id': 1, 'provider': 'facebook', 'name': 'RORE FB', 'status': 'connected', 'removed': False, 'has_login': True, 'external_id': 'x', 'external_name': 'RORE', 'last_error': None, 'last_checked_at': iso(1)}]
    elif path.endswith(('/api/library', '/api/alerts', '/api/series', '/api/channels/providers', '/api/designs', '/api/bin')): body = []
    elif path.endswith('/api/getstarted'): body = {'steps': [], 'done': 0, 'total': 0}
    else: body = {'feeds': [], 'keys': [], 'missed': [], 'schedules': [], 'receiving': [], 'next': None, 'enabled': False, 'can_manage': False, 'broadcast': None, 'items': [], 'alerts': []}
    route.fulfill(status=200, content_type='application/json', body=json.dumps(body))

srv = subprocess.Popen(['./node_modules/.bin/vite', 'preview', '--host', '127.0.0.1', '--port', str(PORT), '--strictPort'], cwd=ROOT, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
try:
    for _ in range(100):
        try: urllib.request.urlopen(f'http://127.0.0.1:{PORT}/', timeout=.3); break
        except Exception: time.sleep(.1)
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=CHROME if os.path.exists(CHROME) else None, headless=True)
        for name, vp in (('phone', {'width': 390, 'height': 844}), ('desktop', {'width': 1280, 'height': 800})):
            for e in ENTRIES: e['acknowledged_at'] = None
            ctx = browser.new_context(viewport=vp, device_scale_factor=2 if name == 'phone' else 1)
            page = ctx.new_page(); page.set_default_timeout(5000); page.route('**/api/**', handle); page.on('pageerror', lambda e: print('ERR', e.stack[:600]))
            page.goto(f'http://127.0.0.1:{PORT}/'); page.wait_for_timeout(1500)
            shot = lambda n: SHOTS and (page.wait_for_timeout(600), page.screenshot(path=str(SHOTS / f'{n}-{name}.png')))
            rows = page.locator('.row', has_text='Stream intro'); page.wait_for_timeout(300)
            assert page.get_by_text('Old rehearsal').count() == 0, 'a failure over a week old must not nag'
            assert page.get_by_role('button', name='Dismiss').count() == 2
            shot('1-home-needs-you')
            page.get_by_role('button', name='Dismiss').first.click(); page.wait_for_timeout(500)
            assert page.get_by_role('button', name='Dismiss').count() == 1
            shot('2-after-dismiss')
            page.get_by_text('Instagram rehearsal').first.click(); page.wait_for_selector('.sheet')
            assert page.get_by_role('button', name='Mark as reviewed').count() == 1
            shot('3-results-sheet')
            page.get_by_role('button', name='Mark as reviewed').click(); page.wait_for_timeout(600)
            assert page.get_by_role('button', name='Dismiss').count() == 0
            page.locator('nav.nav').get_by_role('button', name='Home').click(); page.wait_for_timeout(500)
            assert page.get_by_text("You're all caught up").count() == 1
            shot('4-all-clear')
            ctx.close()
        browser.close()
    print('ok')
finally:
    srv.terminate()
