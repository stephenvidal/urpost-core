"""A transcribing recording says what stage it is in, who is running it and why an earlier try stopped (API faked).
Run after `npm run build`:  python tests/test_job_status.py [screenshot_dir]"""
import json, os, subprocess, sys, time, urllib.request
from datetime import datetime, timezone
from pathlib import Path
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
SHOTS = Path(sys.argv[1]) if len(sys.argv) > 1 else None
CHROME = os.environ.get('CHROME') or '/opt/pw-browsers/chromium'
PORT = 17896
now = datetime.now(timezone.utc).isoformat()
MEDIA = {'id': 7, 'kind': 'recording', 'title': '11_21_2026_Saturday_Service.mp4', 'filename': '11_21_2026_Saturday_Service.mp4', 'content_type': 'video/mp4', 'size': 2_700_000_000,
         'sha256': 'x', 'parent_id': None, 'created_at': now, 'design_id': None, 'generated': False, 'alt': None, 'keep': False, 'offloaded': False, 'restoring': False, 'moving': False, 'duration': 4679}
JOB = {'id': 1, 'kind': 'transcribe', 'subject': {'media_id': 7}, 'payload': {}, 'status': 'leased', 'attempts': 2, 'max_attempts': 3, 'progress': 0.41,
       'stage': 'Transcribing, 31:12 of 1:18:00 heard', 'worker': 'church-pc', 'result': {}, 'error': 'church-pc stopped answering while it was downloading the recording (1.1 GB of 2.7 GB) (no sign of life for 120 seconds).',
       'created_at': now, 'updated_at': now, 'not_before': None}
STATES = {'running': JOB, 'download': {**JOB, 'progress': 0.04, 'stage': 'Downloading the recording (310 MB of 2.7 GB)'},
          'waiting': {**JOB, 'status': 'queued', 'progress': 0, 'stage': None, 'worker': None},
          # Dec 11, 2026: a queued job says why it hasn't started (addons.why_waiting) instead of just sitting there
          'held': {**JOB, 'status': 'queued', 'attempts': 0, 'progress': 0, 'stage': None, 'worker': None, 'error': None,
                   'held': True, 'waiting': 'Waiting for the service at 11:00 AM to finish: heavy work pauses from 20 minutes before a service until it is over, so the broadcast keeps the computer to itself'}}
STATES['forced'] = {**STATES['held'], 'held': False, 'forced': True, 'waiting': 'Started now by an admin; the add-on picks it up in a moment'}
FORCED = []
state = {'job': 'running'}

def handle(route):
    path = route.request.url.split('?')[0]
    if path.endswith('/force'):
        FORCED.append(path); state['job'] = 'forced'
        return route.fulfill(status=200, content_type='application/json', body=json.dumps(STATES['forced']))
    if path.endswith('/api/auth/me'): body = {'email': 'a@b.c', 'name': 'Ana', 'role': 'owner', 'org': {'id': 1, 'slug': 'o', 'name': 'Grace Chapel', 'timezone': 'America/New_York', 'church': {'service_name': 'Weekly service', 'service_day': 6, 'service_time': '11:00', 'study_name': 'Study', 'study_day': 2, 'study_time': '19:00', 'speaker': '', 'default_privacy': 'public', 'saved': False}}, 'permissions': ['library.write', 'jobs.create', 'jobs.read', 'library.settings', 'content.approve', 'schedule.edit', 'jobs.force']}
    elif path.endswith('/api/library'): body = [MEDIA]
    elif path.endswith('/api/jobs'): body = [STATES[state['job']]]
    elif path.endswith('/api/jobs/kinds'): body = ['transcribe', 'draft']
    elif path.endswith(('/api/alerts', '/api/series', '/api/designs', '/api/studio/templates', '/api/studio/templates/alike', '/api/bin', '/api/channels', '/api/content', '/api/calendar')): body = []
    elif path.endswith('/api/library/uploads/limits') or 'limit' in path: body = {'limit_mb': 4096, 'free_mb': 50000}
    elif path.endswith('/api/getstarted'): body = {'steps': [], 'done': 0, 'total': 0}
    else: body = {'feeds': [], 'keys': [], 'missed': [], 'schedules': [], 'receiving': [], 'next': None, 'enabled': False, 'can_manage': False, 'broadcast': None, 'items': [], 'alerts': [], 'files': [], 'folders': []}
    route.fulfill(status=200, content_type='application/json', body=json.dumps(body))

srv = subprocess.Popen(['./node_modules/.bin/vite', 'preview', '--host', '127.0.0.1', '--port', str(PORT), '--strictPort'], cwd=ROOT, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
try:
    for _ in range(100):
        try: urllib.request.urlopen(f'http://127.0.0.1:{PORT}/', timeout=.3); break
        except Exception: time.sleep(.1)
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=CHROME if os.path.exists(CHROME) else None, headless=True)
        for name, vp in (('phone', {'width': 390, 'height': 844}), ('desktop', {'width': 1280, 'height': 800})):
            ctx = browser.new_context(viewport=vp, device_scale_factor=2 if name == 'phone' else 1)
            page = ctx.new_page(); page.set_default_timeout(6000); page.route('**/api/**', handle); page.on('pageerror', lambda e: print('ERR', e.stack[:600]))
            page.goto(f'http://127.0.0.1:{PORT}/'); page.wait_for_timeout(1200)
            page.locator('nav.nav').get_by_role('button', name='Studio').first.click(force=True); page.wait_for_timeout(800)
            page.locator('main').get_by_text('Files', exact=True).first.click(); page.wait_for_timeout(400)
            page.get_by_text('11_21_2026_Saturday_Service').first.click(); page.wait_for_selector('[data-testid=job-status]')
            box = page.locator('[data-testid=job-status]')
            text = box.inner_text()
            assert 'Transcribing 41% (try 2 of 3)' in text and 'Transcribing, 31:12 of 1:18:00 heard · on church-pc' in text and 'Try 1 stopped: church-pc stopped answering' in text, text
            assert page.locator('[role=progressbar]').get_attribute('aria-valuenow') == '41'
            box.scroll_into_view_if_needed()
            if SHOTS: page.wait_for_timeout(500); page.screenshot(path=str(SHOTS / f'1-running-retry-{name}.png'))
            ctx.close()
        # A queued transcript says why it waits, light and dark.
        state['job'] = 'held'
        for name, vp, scheme in (('phone', {'width': 390, 'height': 844}, 'light'), ('phone-dark', {'width': 390, 'height': 844}, 'dark'), ('desktop', {'width': 1280, 'height': 800}, 'light')):
            ctx = browser.new_context(viewport=vp, device_scale_factor=2 if 'phone' in name else 1, color_scheme=scheme)
            page = ctx.new_page(); page.set_default_timeout(6000); page.route('**/api/**', handle); page.on('pageerror', lambda e: print('ERR', e.stack[:600]))
            page.goto(f'http://127.0.0.1:{PORT}/'); page.wait_for_timeout(1200)
            page.locator('nav.nav').get_by_role('button', name='Studio').first.click(force=True); page.wait_for_timeout(800)
            page.locator('main').get_by_text('Files', exact=True).first.click(); page.wait_for_timeout(400)
            page.get_by_text('11_21_2026_Saturday_Service').first.click(); page.wait_for_selector('[data-testid=job-waiting]')
            text = page.locator('[data-testid=job-status]').inner_text()
            assert 'Waiting to be transcribed' in text and 'Waiting for the service at 11:00 AM to finish' in text, text
            page.locator('[data-testid=job-status]').scroll_into_view_if_needed()
            if SHOTS: page.wait_for_timeout(500); page.screenshot(path=str(SHOTS / f'2-queued-says-why-{name}.png'))
            # An admin can start it now (with a confirm); afterwards it says who started it.
            page.once('dialog', lambda d: d.accept())
            page.locator('[data-testid=job-start-now]').click()
            page.wait_for_selector('text=Started now by an admin')
            assert FORCED and page.locator('[data-testid=job-start-now]').count() == 0
            if SHOTS: page.wait_for_timeout(500); page.screenshot(path=str(SHOTS / f'3-started-now-{name}.png'))
            FORCED.clear(); state['job'] = 'held'
            ctx.close()
        browser.close()
    print('ok')
finally:
    srv.terminate()
