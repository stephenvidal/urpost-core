"""Dec 10, 2026: Stephen approved a Bible study and couldn't find its cinematic version to schedule. It was waiting on
the transcript check, which only showed on What airs. The Overview now says where the cinematic version is and opens
What airs at its panel. Real browser against the built app, API faked.
Run after `npm run build`:  python tests/test_cinematic_overview.py [screenshot_dir]"""

import json, os, subprocess, sys, time, urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
SHOTS = Path(sys.argv[1]) if len(sys.argv) > 1 else None
CHROME = os.environ.get('CHROME') or '/opt/pw-browsers/chromium'
PORT = 17941
at = lambda d: (datetime.now(timezone.utc) + timedelta(days=d)).isoformat()
TITLE = 'Consecration Is Warfare Part 2'


def rev(n, approved, media_id=None, data=None):
    return {'rev': n, 'body': 'Bible Study. Join us as Bishop Curtis teaches.', 'title': TITLE, 'approved': approved, 'author_kind': 'person',
            'created_at': at(-1), 'author_name': 'Ana', 'approved_by': 1 if approved else None, 'approved_at': at(-1) if approved else None, 'data': data or {},
            'media_id': media_id, 'thumbnail_id': 82, 'upcoming_thumbnail_mode': 'leave_unchanged', 'replay_thumbnail_id': None}


ITEMS = [{'id': i, 'seg': i, 'start': 60.0 * i, 'end': 60.0 * i + 2, 'heard': w, 'suggest': s, 'why': 'A Bible book', 'kind': 'scripture', 'source': 'ai',
          'decision': None, 'final': None, 'remember': False, 'line': f'Turn with me to {w} chapter {i}.'} for i, (w, s) in enumerate([('Habakuk', 'Habakkuk'), ('Leviticus', 'Leviticus'), ('Romance', 'Romans')])]
CASES = {
    'waits': {'review': {'id': 5, 'status': 'open', 'transcript_id': 88, 'recording_id': 84, 'model': 'm', 'items': ITEMS, 'then_content_id': 51, 'result': {},
                         'created_at': at(-1), 'saved_at': None}, 'versions': [], 'using': None, 'job': None},
    'making': {'review': None, 'versions': [], 'using': None,
               'job': {'id': 9, 'kind': 'cinematic', 'subject': {}, 'status': 'leased', 'progress': .4, 'stage': 'Drawing 22:10 of 56:22', 'worker': 'cinematic',
                       'error': None, 'attempts': 1, 'max_attempts': 3, 'result': None, 'created_at': at(0)}},
    'approve': {'review': None, 'versions': [{'id': 90, 'title': 'cinematic', 'size': 1, 'created_at': at(0)}], 'using': 90, 'job': None},
    'failed': {'review': None, 'versions': [], 'using': None,
               'job': {'id': 319, 'kind': 'cinematic', 'subject': {}, 'status': 'failed', 'progress': .94, 'stage': None, 'worker': 'f4', 'attempts': 2, 'max_attempts': 2,
                       'result': {}, 'created_at': at(0), 'error': "HTTPStatusError: Client error '409 Conflict' for url 'http://core:8200/api/addon/uploads/16/finish'\nFor more information check: https://developer.mozilla.org/en-US/docs/Web/HTTP/Status/409"}},
    'plain': {'review': None, 'versions': [], 'using': None, 'job': None},
}
CUR = {'case': 'waits'}


def revs():
    return [rev(1, True), rev(2, False, 90, {'cinematic': {'job_id': 9, 'media_id': 90}})] if CUR['case'] == 'approve' else [rev(1, True)]


def content():
    r = revs()
    return {'id': 51, 'title': TITLE, 'kind': 'broadcast', 'media_id': 84, 'series_id': 5, 'created_at': at(-2), 'latest_rev': r[-1]['rev'],
            'latest_approved_rev': 1, 'archived_at': None, 'revisions': r, 'plan': None, 'content_plan': None, 'airs': None}


def cine():
    c = CASES[CUR['case']]
    return {'possible': True, 'recording_id': 84, 'sound_only': False, 'transcript': {'id': 88, 'words': True}, 'addon': True, 'transcribe_addon': True,
            'job': c['job'], 'transcribe_job': None, 'versions': c['versions'], 'using': c['using'], 'auto': False, 'check': True, 'proofread_addon': True,
            'review': c['review'], 'proofread_job': None}


def handle(route, req):
    path = req.url.split('?')[0]
    if path.endswith('/api/auth/me'):
        body = {'email': 'a@b.c', 'name': 'Ana', 'role': 'owner', 'org': {'id': 1, 'slug': 'o', 'name': 'Grace Chapel', 'timezone': 'America/New_York', 'church': {'service_name': 'Saturday Service', 'service_day': 5, 'service_time': '11:00', 'study_name': 'Bible Study', 'study_day': 1, 'study_time': '19:30', 'speaker': '', 'default_privacy': 'public', 'saved': True}},
                'permissions': ['content.write', 'content.approve', 'schedule.edit', 'library.write', 'jobs.create']}
    elif path.endswith('/api/content'): body = [content()]
    elif path.endswith('/api/content/51'): body = content()
    elif path.endswith('/api/content/51/cinematic'): body = cine()
    elif path.endswith(('/api/channels', '/api/series', '/api/library', '/api/alerts', '/api/bin', '/api/plans', '/api/designs', '/api/postplan/services', '/api/jobs', '/api/calendar')): body = []
    elif path.endswith('/api/getstarted'): body = {'steps': [], 'done': 0, 'total': 0}
    else: body = {'feeds': [], 'keys': [], 'missed': [], 'schedules': [], 'items': [], 'alerts': [], 'kinds': [], 'state': 'none', 'groups': [], 'last': None, 'presets': [], 'ranges': [], 'possible': False}
    route.fulfill(status=200, content_type='application/json', body=json.dumps(body))


EXPECT = {'waits': ('The cinematic version waits for you', 'Check 3 places'), 'making': ('Making the cinematic version', 'Drawing 22:10'),
          'approve': ('Approve revision 2 to air the cinematic version', 'Until it is approved'),
          'failed': ("The cinematic version didn't work", 'urPost turned down the finished video (409)')}

srv = subprocess.Popen(['./node_modules/.bin/vite', 'preview', '--host', '127.0.0.1', '--port', str(PORT), '--strictPort'], cwd=ROOT, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
try:
    for _ in range(100):
        try: urllib.request.urlopen(f'http://127.0.0.1:{PORT}/', timeout=.3); break
        except Exception: time.sleep(.1)
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=CHROME if os.path.exists(CHROME) else None, headless=True)
        for name, vp, scheme in (('phone', {'width': 390, 'height': 844}, 'light'), ('phone', {'width': 390, 'height': 844}, 'dark'), ('desktop', {'width': 1280, 'height': 900}, 'light')):
            for case in ('waits', 'making', 'approve', 'failed', 'plain'):
                CUR['case'] = case
                ctx = browser.new_context(viewport=vp, device_scale_factor=2, color_scheme=scheme)
                ctx.add_init_script("localStorage.setItem('tab', 'service'); localStorage.setItem('service-id', '51'); localStorage.setItem('getstarted-hidden:1', '1')")
                page = ctx.new_page(); page.set_default_timeout(6000); page.route('**/api/**', handle)
                errs = []; page.on('pageerror', lambda e: errs.append(str(e)[:400]))
                page.goto(f'http://127.0.0.1:{PORT}/'); page.wait_for_timeout(1500)
                card = page.get_by_test_id('overview-cinematic')
                if case == 'plain':
                    page.wait_for_timeout(500)
                    assert card.count() == 0, 'nothing to say about a service with no cinematic version'
                    ctx.close(); continue
                card.wait_for()
                txt = card.inner_text()
                assert all(x in txt for x in EXPECT[case]), (case, txt)
                assert page.evaluate('document.documentElement.scrollWidth <= window.innerWidth'), 'no sideways scroll'
                if SHOTS:
                    card.scroll_into_view_if_needed(); page.wait_for_timeout(300)
                    card.locator('xpath=..').screenshot(path=str(SHOTS / f'{[1, 2, 3, 5][list(EXPECT).index(case)]}-overview-{case}-{name}-{scheme}.png'))
                if case == 'waits':
                    page.locator('section, .card').filter(has=card).get_by_role('button', name='Check the transcript').first.click(); page.wait_for_timeout(1200)
                    panel = page.get_by_test_id('cinematic-panel'); panel.wait_for()
                    assert 'Check the transcript' in panel.inner_text()
                    if SHOTS: page.wait_for_timeout(400); page.screenshot(path=str(SHOTS / f'4-what-airs-check-{name}-{scheme}.png'))
                if case == 'failed':
                    assert 'mozilla' not in page.content().lower() and 'core:8200' not in txt
                    page.locator('section, .card').filter(has=card).get_by_role('button', name='Try again on What airs').first.click(); page.wait_for_timeout(1200)
                    panel = page.get_by_test_id('cinematic-panel'); panel.wait_for()
                    pt = panel.inner_text()
                    assert 'urPost turned down the finished video (409)' in pt and 'mozilla' not in pt.lower() and 'Make the cinematic version' in pt, pt
                    if SHOTS: page.wait_for_timeout(400); panel.screenshot(path=str(SHOTS / f'6-what-airs-failed-{name}-{scheme}.png'))
                if case == 'approve': assert page.get_by_test_id('overview-cinematic').locator('xpath=..').get_by_role('button', name='Review and approve').count() == 1
                assert not errs, errs
                ctx.close()
        browser.close()
    print('ok')
finally:
    srv.terminate()
