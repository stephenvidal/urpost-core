"""Login expiry warnings: "Login expires in N days" on Channels, in Home's Needs you, and on Ready to air when the login
ends before the service. Real browser against the built app (API faked). Run after `npm run build`:
python tests/test_login_expiry.py [screenshot_dir]"""
import json, os, subprocess, sys, time, urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
SHOTS = Path(sys.argv[1]) if len(sys.argv) > 1 else None
CHROME = os.environ.get('CHROME') or '/opt/pw-browsers/chromium'
PORT = 17899
at = lambda d: (datetime.now(timezone.utc) + timedelta(days=d)).isoformat()
CHURCH = {'service_name': 'Sunday service', 'service_day': 6, 'service_time': '11:00', 'study_name': 'Study', 'study_day': 2, 'study_time': '19:00', 'speaker': '', 'default_privacy': 'public', 'saved': True}
CH = lambda i, prov, name, days, kind: {'id': i, 'provider': prov, 'name': name, 'status': 'connected', 'removed': False, 'has_login': True, 'external_id': str(i), 'external_name': name, 'last_error': None, 'last_checked_at': at(-1),
                                       'login_expires_at': at(days + 0.4) if days is not None else None, 'login_expiry_kind': kind, 'login_expires_in_days': days}
CHANNELS = [CH(1, 'youtube', 'RORE YouTube', 5, 'google_testing'), CH(2, 'facebook', 'RORE Facebook', 61, 'data_access'), CH(3, 'instagram', 'RORE Instagram', None, None)]
REV = {'rev': 1, 'body': 'Join us.', 'title': None, 'approved': True, 'author_kind': 'person', 'created_at': at(-1), 'author_name': 'Ana', 'approved_by': 1, 'data': {}, 'media_id': None, 'thumbnail_id': 7, 'upcoming_thumbnail_mode': 'custom', 'replay_thumbnail_id': None}
CONTENT = [{'id': 1, 'title': 'Walking in the Spirit', 'kind': 'broadcast', 'media_id': 5, 'series_id': None, 'created_at': at(-2), 'latest_rev': 1, 'revisions': [REV], 'latest_approved_rev': 1, 'archived_at': None}]
ENTRIES = [{'id': 9, 'content_id': 1, 'rev': 1, 'scheduled_at': at(8), 'destinations': [1, 2], 'status': 'scheduled', 'note': None, 'acknowledged_at': None, 'live': True, 'deliveries': []}]

def handle(route, req):
    path = req.url.split('?')[0]
    if path.endswith('/api/auth/me'): body = {'email': 'a@b.c', 'name': 'Ana', 'role': 'owner', 'org': {'id': 1, 'slug': 'o', 'name': 'Grace Chapel', 'timezone': 'America/New_York', 'church': CHURCH}, 'permissions': ['content.write', 'content.approve', 'schedule.edit', 'library.write', 'channels.manage']}
    elif '/api/broadcasts/' in path: body = {'id': 10, 'entry_id': 9, 'status': 'scheduled', 'checks': {}, 'destinations': [], 'checking': False}
    elif path.endswith('/api/content/1/cinematic'): body = {'possible': False}
    elif path.endswith('/api/calendar'): body = ENTRIES
    elif path.endswith('/api/content'): body = CONTENT
    elif path.endswith('/api/channels'): body = CHANNELS
    elif path.endswith('/api/channels/providers'): body = [{'key': 'youtube', 'label': 'YouTube', 'posts': True, 'live': True, 'fields': ['client_id', 'client_secret', 'refresh_token']}, {'key': 'facebook', 'label': 'Facebook Page', 'posts': True, 'live': True, 'fields': ['token']}, {'key': 'instagram', 'label': 'Instagram', 'posts': True, 'live': False, 'fields': ['token']}]
    elif path.endswith('/api/getstarted'): body = {'steps': [], 'done': 0, 'total': 0}
    elif path.endswith('/api/connect/apps'): body = {'google': {'configured': True, 'client_id': 'x'}, 'facebook': {'configured': True, 'app_id': 'y'}, 'redirect_uris': {'google': '', 'facebook': ''}}
    elif path.endswith(('/api/library', '/api/alerts', '/api/series', '/api/designs', '/api/bin')): body = []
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
                ctx = browser.new_context(viewport=vp, device_scale_factor=2, color_scheme=scheme)
                page = ctx.new_page(); page.set_default_timeout(5000); page.route('**/api/**', handle)
                errs = []; page.on('pageerror', lambda e: errs.append(e.stack[:600]))
                page.goto(f'http://127.0.0.1:{PORT}/'); page.wait_for_timeout(1200)
                page.get_by_role('button', name='Open the service').click()
                ready = page.locator('section', has_text='Preparation ·').last
                assert 'RORE YouTube: login expires before the service' in ready.inner_text(), ready.inner_text()
                assert ready.get_by_role('button', name='Reconnect').count() == 1
                if SHOTS: ready.scroll_into_view_if_needed(); ready.screenshot(path=str(SHOTS / f'1-ready-{name}-{scheme}.png'))
                page.locator('nav.nav').get_by_role('button', name='Home').first.click()
                needs = page.locator('section', has_text='Needs you').last
                assert 'Login expires in 5 days' in needs.inner_text() and 'RORE Facebook' not in needs.inner_text()
                if SHOTS: needs.screenshot(path=str(SHOTS / f'2-needs-you-{name}-{scheme}.png'))
                needs.get_by_text('Login expires in 5 days').click(); page.wait_for_timeout(500)
                rows = page.locator('.list .row')
                assert page.get_by_text('Login expires in 5 days. Sign in again to keep it working.').count() == 1
                assert page.get_by_text('Login expires in 61 days').count() == 0
                assert page.evaluate('document.documentElement.scrollWidth <= window.innerWidth')
                SHOTS and (page.wait_for_timeout(300), page.screenshot(path=str(SHOTS / f'3-channels-{name}-{scheme}.png')))
                page.get_by_role('button', name='Manage RORE YouTube').click(); page.wait_for_selector('.sheet')
                assert page.get_by_text('Testing mode', exact=False).count() >= 1
                SHOTS and (page.wait_for_timeout(300), page.screenshot(path=str(SHOTS / f'4-sheet-{name}-{scheme}.png')))
                assert not errs, errs
                ctx.close()
        browser.close()
    print('ok')
finally:
    srv.terminate()
