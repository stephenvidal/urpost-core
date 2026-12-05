"""Settings › Storage in a real browser against the built app (API faked): where recordings live, what uses the disk,
the NAS wait and the R2 limit, reached from Limits and status. Run after `npm run build`:
python tests/test_storage.py [screenshot_dir]"""
import json, os, subprocess, sys, time, urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path
from playwright.sync_api import sync_playwright


ROOT = Path(__file__).resolve().parents[1]
SHOTS = Path(sys.argv[1]) if len(sys.argv) > 1 else None
CHROME = os.environ.get('CHROME') or '/opt/pw-browsers/chromium'
PORT = 17911
GB = 1024 ** 3
ago = lambda **kw: (datetime.now(timezone.utc) - timedelta(**kw)).isoformat()
ahead = lambda **kw: (datetime.now(timezone.utc) + timedelta(**kw)).isoformat()
saved = []
M = lambda key, label, used, limit, pct, level, note='', **kw: {'key': key, 'label': label, 'used': used, 'limit': limit, 'unit': 'bytes', 'pct': pct, 'level': level, 'note': note, 'period': '', **kw}
REPORT = {'meters': [M('r2', 'R2 storage', 3.48 * GB, 10 * GB, 34.8, 'ok', '9 files in the bucket', set=True, measured=True),
                     M('disk', 'Server disk', 42.5 * GB, 50.9 * GB, 83.6, 'near', '7.8 GB free')],
          'parts': [], 'near': ['disk'], 'broken': [], 'thresholds': {'near': 80, 'over': 95}}
CHURCH = {'service_name': 'Weekly service', 'service_day': 6, 'service_time': '11:00', 'study_name': 'Study', 'study_day': 2, 'study_time': '19:00', 'speaker': '', 'default_privacy': 'public', 'saved': True}


def storage(days=3, budget=8.0, when_full=True):
    return {
        'rules': {'offload_days': days, 'offload_when_full': when_full, 'full_pct': 80, 'r2_budget_gb': budget, 'r2_free_gb': 10, 'saved': True},
        'can_change': True, 'disk_full': True, 'wait_days': 0,
        'server': {'used': 42.5 * GB, 'total': 50.9 * GB, 'free': 7.8 * GB, 'pct': 83.6, 'outside': 30.2 * GB,
                   'folders': {'media': 11.5 * GB, 'streambox': 0.2 * GB, 'backups': 0.05 * GB, 'work': 0.4 * GB, 'fonts': 0.01 * GB, 'database': 0.1 * GB, 'other_data': 0.04 * GB}},
        'nas': {'connected': True, 'count': 0, 'bytes': 0},
        'here': [
            {'id': 46, 'title': "God's Wisdom Sets You Apart From The Foolish", 'size': 2.6 * GB, 'made_from': None, 'keep': False, 'aired_at': ago(hours=5), 'moves_at': ago(hours=5), 'why': 'Moves next', 'ready': True, 'moving': False},
            {'id': 77, 'title': 'cinematic-blackout-46.mp4', 'size': 2.6 * GB, 'made_from': 46, 'keep': False, 'aired_at': ago(hours=5), 'moves_at': ago(hours=5), 'why': 'Moves next', 'ready': True, 'moving': False},
            {'id': 61, 'title': 'Spirits That Come To Hijack Your Purpose', 'size': 2.4 * GB, 'made_from': None, 'keep': False, 'aired_at': ago(days=4), 'moves_at': ago(days=1), 'why': 'Being moved to the NAS now', 'ready': False, 'moving': True},
            {'id': 70, 'title': 'Consecration Is Warfare', 'size': 2.2 * GB, 'made_from': None, 'keep': False, 'aired_at': None, 'moves_at': None, 'why': 'It is scheduled', 'ready': False, 'moving': False},
            {'id': 12, 'title': 'Church anniversary 2025', 'size': 1.7 * GB, 'made_from': None, 'keep': True, 'aired_at': ago(days=40), 'moves_at': None, 'why': 'It is tagged Keep', 'ready': False, 'moving': False},
        ],
        'r2': {'set': True, 'budget': budget, 'free': 10, 'usage': {'bytes': 3.48 * GB, 'objects': 9, 'parts': {'recordings': 3.4 * GB, 'backups': 0.08 * GB, 'other': 0}, 'at': ago(minutes=20)},
               'last_tidy': {'at': ago(minutes=20), 'removed': [], 'freed': 0, 'error': None, 'over': False}},
    }


def handle(route, _req=None, role='owner', perms=('library.settings', 'limits.read', 'channels.manage', 'addons.manage', 'people.manage')):
    req = route.request; path = req.url.split('?')[0]
    if path.endswith('/api/auth/me'): body = {'email': 'a@b.c', 'name': 'Ana', 'role': role, 'org': {'id': 1, 'slug': 'o', 'name': 'Grace Chapel', 'timezone': 'America/New_York', 'church': CHURCH}, 'permissions': list(perms)}
    elif path.endswith('/api/limits'): body = REPORT
    elif path.endswith('/api/storage') and req.method == 'PUT':
        b = json.loads(req.post_data); saved.append(b); body = storage(b['offload_days'], b['r2_budget_gb'], b['offload_when_full'])
    elif path.endswith('/api/storage'): body = storage(*((saved[-1]['offload_days'], saved[-1]['r2_budget_gb']) if saved else ()))
    elif path.endswith('/api/storage/r2/tidy'): body = {'ok': True, 'removed': [], 'freed': 0, 'over': False}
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
                saved.clear()
                ctx = browser.new_context(viewport=vp, device_scale_factor=2, color_scheme=scheme)
                page = ctx.new_page(); page.set_default_timeout(5000); page.route('**/api/**', handle)
                errs = []; page.on('pageerror', lambda e: errs.append(e.stack[:600]))
                page.goto(f'http://127.0.0.1:{PORT}/'); page.wait_for_timeout(1200)
                page.locator('.limits-note').click(); page.wait_for_selector('.limits-grid')
                page.locator('.limit', has_text='Server disk').get_by_role('button', name='See what uses it').click()
                page.wait_for_selector('.storage-where')
                assert page.get_by_role('heading', name='Storage').count() >= 1
                assert page.get_by_text('Moves next').count() == 2 and page.get_by_text('Moving now').count() == 1
                assert page.get_by_text('Kept here').count() == 1 and page.get_by_text('edited copy').count() == 1
                assert page.get_by_text('Over 80%, so services that aired move').count() == 1
                assert page.get_by_text('Outside urPost (Docker').count() == 1
                assert page.evaluate('document.documentElement.scrollWidth <= window.innerWidth'), 'no sideways scroll'
                if SHOTS: page.wait_for_timeout(300); page.screenshot(path=str(SHOTS / f'1-storage-{name}-{scheme}.png'), full_page=True)
                assert page.get_by_role('button', name='Save rules').count() == 0  # nothing changed yet
                page.get_by_label('Move a service to the NAS this many days after it aired').fill('1')
                page.get_by_label('Keep R2 under (GB)').fill('7')
                if SHOTS and scheme == 'light': page.wait_for_timeout(300); page.get_by_label('Move a service to the NAS this many days after it aired').scroll_into_view_if_needed(); page.screenshot(path=str(SHOTS / f'3-changed-{name}.png'))
                page.get_by_role('button', name='Save rules').first.click(); page.wait_for_timeout(500)
                assert saved and saved[-1] == {'offload_days': 1, 'offload_when_full': True, 'r2_budget_gb': 7}, saved
                page.get_by_role('button', name='Tidy R2 now').click(); page.wait_for_timeout(400)
                if SHOTS and scheme == 'light': page.get_by_text('R2 copies').first.scroll_into_view_if_needed(); page.wait_for_timeout(300); page.screenshot(path=str(SHOTS / f'2-r2-{name}.png'))
                assert not errs, errs
                ctx.close()
        browser.close()
    print('storage page ok')
finally:
    srv.terminate()
