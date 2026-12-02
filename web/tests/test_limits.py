"""Settings › Limits and status and the Home note, in a real browser against the built app (API faked).
Run after `npm run build`:  python tests/test_limits.py [screenshot_dir]"""
import json, os, subprocess, sys, time, urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
SHOTS = Path(sys.argv[1]) if len(sys.argv) > 1 else None
CHROME = os.environ.get('CHROME') or '/opt/pw-browsers/chromium'
PORT = 17897
GB = 1024 ** 3
ago = lambda **kw: (datetime.now(timezone.utc) - timedelta(**kw)).isoformat()
M = lambda key, label, used, limit, unit, pct, level, note='', period='', **kw: {'key': key, 'label': label, 'used': used, 'limit': limit, 'unit': unit, 'pct': pct, 'level': level, 'note': note, 'period': period, **kw}
REPORT = {
    'meters': [
        M('r2', 'R2 storage', 8.4 * GB, 10 * GB, 'bytes', 84.0, 'near', '212 files in the bucket', set=True, measured=True, at=ago(minutes=20)),
        M('disk', 'Server disk', 31 * GB, 77 * GB, 'bytes', 40.3, 'ok', '46.0 GB free'),
        M('youtube', 'YouTube units today', 1350, 3000, 'units', 45.0, 'ok', "Live chat reads, counted per UTC day. Our own ceiling, kept well under YouTube's 10,000 a day.", 'day'),
        M('ai', 'Ask urPost this month', 1.93, 2.0, 'usd', 96.5, 'over', '41 requests. An estimate from the service\'s token counts, not a bill.', 'month', set=True),
        M('pictures', 'AI pictures this month', 12, 60, 'pictures', 20.0, 'ok', '', 'month', set=True),
    ],
    'parts': [
        {'key': 'player', 'label': 'Website player', 'state': 'ok', 'last_at': ago(minutes=2), 'detail': 'A page asked what is on air.', 'group': ''},
        {'key': 'heartbeat', 'label': 'Outside check (Worker)', 'state': 'ok', 'last_at': ago(seconds=40), 'detail': 'Asks every minute.', 'group': ''},
        {'key': 'streambox', 'label': 'Streambox receiver', 'state': 'ok', 'last_at': ago(seconds=4), 'detail': 'The receiver answers.', 'group': ''},
        {'key': 'alerts', 'label': 'Alerts', 'state': 'ok', 'last_at': ago(hours=3), 'detail': 'Sent to telegram.', 'group': ''},
        {'key': 'addon:1', 'label': 'Transcripts', 'state': 'ok', 'last_at': ago(seconds=8), 'detail': 'On this server. Asking for work.', 'group': 'Add-ons'},
        {'key': 'addon:4', 'label': 'Church PC', 'state': 'broken', 'last_at': ago(days=5), 'detail': "On another computer. Work for transcribe is waiting and it hasn't asked for any.", 'group': 'Add-ons'},
        {'key': 'backup', 'label': 'Nightly backup', 'state': 'ok', 'last_at': ago(hours=9), 'detail': '14 kept on this server.', 'group': 'Backups'},
        {'key': 'offsite', 'label': 'Off-site copy (R2)', 'state': 'ok', 'last_at': ago(hours=9), 'detail': 'Copied after the last backup.', 'group': 'Backups'},
        {'key': 'channel:1', 'label': 'RORE YouTube', 'state': 'ok', 'last_at': ago(days=1), 'detail': 'Login checked.', 'group': 'Channel logins'},
        {'key': 'channel:2', 'label': 'RORE Facebook', 'state': 'quiet', 'last_at': None, 'detail': 'Not checked yet. Nothing is sent to it until it is.', 'group': 'Channel logins'},
    ],
    'near': ['r2', 'ai'], 'broken': ['addon:4'], 'thresholds': {'near': 80, 'over': 95},
}
CHURCH = {'service_name': 'Weekly service', 'service_day': 6, 'service_time': '11:00', 'study_name': 'Study', 'study_day': 2, 'study_time': '19:00', 'speaker': '', 'default_privacy': 'public', 'saved': True}

def handle(route, _req=None, role='owner', perms=('library.settings', 'limits.read', 'channels.manage', 'addons.manage', 'people.manage')):
    req = route.request; path = req.url.split('?')[0]
    if path.endswith('/api/auth/me'): body = {'email': 'a@b.c', 'name': 'Ana', 'role': role, 'org': {'id': 1, 'slug': 'o', 'name': 'Grace Chapel', 'timezone': 'America/New_York', 'church': CHURCH}, 'permissions': list(perms)}
    elif path.endswith('/api/limits'): body = REPORT
    elif path.endswith('/api/limits/r2/measure'): body = {'ok': True, 'error': None, 'bytes': 8.4 * GB}
    elif path.endswith('/api/getstarted'): body = {'steps': [], 'done': 0, 'total': 0}
    elif path.endswith(('/api/calendar', '/api/content', '/api/channels', '/api/library', '/api/alerts', '/api/series', '/api/channels/providers', '/api/designs', '/api/bin')): body = []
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
                shot = lambda n: SHOTS and (page.wait_for_timeout(400), page.screenshot(path=str(SHOTS / f'{n}-{name}-{scheme}.png'), full_page=n != '1-home'))
                note = page.locator('.limits-note')
                assert note.count() == 1 and 'Church PC needs a look' in note.inner_text() and 'R2 storage at 84%' in note.inner_text()
                shot('1-home')
                note.click(); page.wait_for_selector('.limits-grid')
                assert page.locator('.limit').count() == 5
                assert page.locator('.limit.over').count() == 1 and page.locator('.limit.near').count() == 1
                assert page.get_by_text('8.4 GB').count() == 1 and page.get_by_text('US$1.93').count() == 1
                for g in ('Add-ons', 'Backups', 'Channel logins'): assert page.get_by_role('heading', name=g).count() == 1
                assert page.evaluate('document.documentElement.scrollWidth <= window.innerWidth'), 'no sideways scroll'
                shot('2-limits')
                if SHOTS: page.get_by_role('heading', name='Add-ons').scroll_into_view_if_needed(); page.wait_for_timeout(300); page.screenshot(path=str(SHOTS / f'3-status-{name}-{scheme}.png'))
                page.get_by_role('button', name='Measure now').click(); page.wait_for_timeout(400)
                assert not errs, errs
                ctx.close()
        # Settings lists it; a producer (no limits.read) sees no note and no menu item
        ctx = browser.new_context(viewport={'width': 390, 'height': 844})
        page = ctx.new_page(); page.route('**/api/**', lambda r, q: handle(r, q, 'producer', ('library.write',)))
        page.goto(f'http://127.0.0.1:{PORT}/'); page.wait_for_timeout(1000)
        assert page.locator('.limits-note').count() == 0
        ctx.close()
        browser.close()
    print('ok')
finally:
    srv.terminate()
