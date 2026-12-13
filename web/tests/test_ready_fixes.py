"""Home › Preparation · a button per missing item (Auto-design, Use last week's, Review and approve, Reconnect), in a real
browser against the built app (API faked). Run after `npm run build`:  python tests/test_ready_fixes.py [screenshot_dir]"""
import json, os, subprocess, sys, time, urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
SHOTS = Path(sys.argv[1]) if len(sys.argv) > 1 else None
CHROME = os.environ.get('CHROME') or '/opt/pw-browsers/chromium'
PORT = 17898
at = lambda d: (datetime.now(timezone.utc) + timedelta(days=d)).isoformat()
CHURCH = {'service_name': 'Sunday service', 'service_day': 6, 'service_time': '11:00', 'study_name': 'Study', 'study_day': 2, 'study_time': '19:00', 'speaker': '', 'default_privacy': 'public', 'saved': True}
R = lambda rev, approved, thumb, body='Join us this Sunday.', made=-1: {'rev': rev, 'body': body, 'title': None, 'approved': approved, 'author_kind': 'person', 'created_at': at(made), 'author_name': 'Ana', 'approved_by': 1 if approved else None, 'data': {}, 'media_id': None, 'thumbnail_id': thumb, 'upcoming_thumbnail_mode': 'custom' if thumb else 'leave_unchanged', 'replay_thumbnail_id': None}

def state():
    return {
        'content': [
            {'id': 1, 'title': 'Walking in the Spirit', 'kind': 'broadcast', 'media_id': 5, 'series_id': 3, 'created_at': at(-2), 'latest_rev': 1, 'revisions': [R(1, False, None)], 'latest_approved_rev': None, 'archived_at': None},
            {'id': 2, 'title': 'Faith that works', 'kind': 'broadcast', 'media_id': 6, 'series_id': 3, 'created_at': at(-9), 'latest_rev': 1, 'revisions': [R(1, True, 77, made=-9)], 'latest_approved_rev': 1, 'archived_at': None},
        ],
        'entries': [{'id': 9, 'content_id': 1, 'rev': 1, 'scheduled_at': at(4), 'destinations': [1, 2], 'status': 'scheduled', 'note': None, 'acknowledged_at': None, 'live': True, 'deliveries': []}],
        'channels': [
            {'id': 1, 'provider': 'youtube', 'name': 'RORE YouTube', 'status': 'connected', 'removed': False, 'has_login': True, 'external_id': 'x', 'external_name': 'RORE', 'last_error': None, 'last_checked_at': at(-1)},
            {'id': 2, 'provider': 'facebook', 'name': 'RORE Facebook', 'status': 'error', 'removed': False, 'has_login': True, 'external_id': 'y', 'external_name': 'RORE', 'last_error': 'Session has expired', 'last_checked_at': at(-1)},
        ],
    }

S = state(); CALLS = []
def handle(route, req):
    path = req.url.split('?')[0]
    if path.endswith('/api/auth/me'): body = {'email': 'a@b.c', 'name': 'Ana', 'role': 'owner', 'org': {'id': 1, 'slug': 'o', 'name': 'Grace Chapel', 'timezone': 'America/New_York', 'church': CHURCH}, 'permissions': ['content.write', 'content.approve', 'schedule.edit', 'library.write', 'channels.manage']}
    elif path.endswith('/covers') and req.method == 'PUT':
        b = json.loads(req.post_data); CALLS.append(('covers', b))
        c = S['content'][0]; c['revisions'].append(R(2, False, b['upcoming_thumbnail_id'])); c['latest_rev'] = 2; body = c
    elif '/api/broadcasts/' in path: body = {'id':10,'entry_id':9,'checks':{},'status':'scheduled','destinations':[],'checking':False}
    elif path.endswith('/api/content/1/cinematic'): body = {'possible':False}
    elif path.endswith('/api/calendar'): body = S['entries']
    elif path.endswith('/api/content'): body = S['content']
    elif path.endswith('/api/channels'): body = S['channels']
    elif path.endswith('/api/getstarted'): body = {'steps': [], 'done': 0, 'total': 0}
    elif path.endswith(('/api/library', '/api/alerts', '/api/series', '/api/channels/providers', '/api/designs', '/api/bin')): body = []
    else: body = {'feeds': [], 'keys': [], 'missed': [], 'schedules': [], 'receiving': [], 'next': None, 'enabled': False, 'can_manage': False, 'broadcast': None, 'items': [], 'alerts': []}
    route.fulfill(status=200, content_type='application/json', body=json.dumps(body))

srv = subprocess.Popen(['./node_modules/.bin/vite', 'preview', '--host', '127.0.0.1', '--port', str(PORT), '--strictPort'], cwd=ROOT, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
try:
    for _ in range(100):
        try: urllib.request.urlopen(f'http://127.0.0.1:{PORT}/', timeout=.3); break
        except Exception: time.sleep(.1)
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=CHROME if os.path.exists(CHROME) else None, headless=True)
        for name, vp in (('phone', {'width': 390, 'height': 844}), ('desktop', {'width': 1280, 'height': 900})):
            for scheme in ('light', 'dark'):
                S.clear(); S.update(state()); CALLS.clear()
                ctx = browser.new_context(viewport=vp, device_scale_factor=2, color_scheme=scheme)
                page = ctx.new_page(); page.set_default_timeout(5000); page.route('**/api/**', handle)
                errs = []; page.on('pageerror', lambda e: errs.append(e.stack[:600]))
                page.goto(f'http://127.0.0.1:{PORT}/'); page.wait_for_timeout(1200)
                page.get_by_role('button',name='Open the service').first.click()
                sec = page.locator('section', has_text='Preparation ·').last
                sec.scroll_into_view_if_needed()
                assert 'Preparation · 3 of 6' in sec.inner_text(), sec.inner_text()
                for b in ('Auto-design', "Use last week's", 'Reconnect', 'Review and approve'):
                    assert sec.get_by_role('button', name=b).count() == 1, b
                assert sec.get_by_role('button', name='Fix').count() == 0
                assert 'RORE Facebook: login stopped working' in sec.inner_text()
                assert page.evaluate('document.documentElement.scrollWidth <= window.innerWidth'), 'no sideways scroll'
                SHOTS and (page.wait_for_timeout(300), sec.screenshot(path=str(SHOTS / f'1-ready-{name}-{scheme}.png')))
                sec.get_by_role('button', name="Use last week's").click(); page.wait_for_timeout(700)
                assert CALLS == [('covers', {'expected_rev': 1, 'upcoming_mode': 'custom', 'upcoming_thumbnail_id': 77})], CALLS
                assert 'Preparation · 4 of 6' in sec.inner_text()
                SHOTS and (page.wait_for_timeout(300), sec.screenshot(path=str(SHOTS / f'2-after-reuse-{name}-{scheme}.png')))
                sec.get_by_role('button', name='Review and approve').click(); page.wait_for_selector('.sheet')
                page.keyboard.press('Escape'); page.wait_for_timeout(300)
                sec.get_by_role('button', name='Reconnect').click(); page.wait_for_timeout(400)
                assert page.get_by_role('heading', name='Channels').count() >= 1
                assert not errs, errs
                ctx.close()
        browser.close()
    print('ok')
finally:
    srv.terminate()
