"""Making posts from a service shows where it is: the step, a real progress bar, why it waits, why it stopped, and the
drafts it made, in the sheet and above the board (API faked). Run after `npm run build`:
    python tests/test_make_posts.py [screenshot_dir]"""
import json, os, subprocess, sys, time, urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
SHOTS = Path(sys.argv[1]) if len(sys.argv) > 1 else None
CHROME = os.environ.get('CHROME') or '/opt/pw-browsers/chromium'
PORT = 17897
iso = lambda m=0: (datetime.now(timezone.utc) + timedelta(minutes=m)).isoformat()
SVC = {'broadcast_id': 4, 'title': 'Walking in the Spirit', 'series': 'Saturday service', 'ended_at': iso(-600), 'plan_lines': 0}
STATES = {
    'none': {'state': 'none'},
    'waiting': {'state': 'working', 'step': 'transcript', 'steps': 2, 'phase': 'waiting', 'progress': 0,
                'why': "The add-on hasn't asked for work recently. It may be stopped", 'attempts': 0, 'max_attempts': 3, 'updated_at': iso(-2)},
    'listening': {'state': 'working', 'step': 'transcript', 'steps': 2, 'phase': 'running', 'progress': 0.42, 'stage': 'Transcribing part 7 of 16',
                  'worker': 'vps', 'attempts': 1, 'max_attempts': 3, 'updated_at': iso(-1)},
    'writing': {'state': 'working', 'step': 'drafts', 'steps': 2, 'phase': 'running', 'progress': 0.55, 'stage': 'Writing the study notes',
                'worker': 'urpost-drafts', 'attempts': 1, 'max_attempts': 3, 'updated_at': iso(-1)},
    'done': {'state': 'done', 'step': 'drafts', 'steps': 2, 'made': [
        {'id': 11, 'title': 'Walking in the Spirit: living led, not driven', 'kind': 'video title', 'archived': False},
        {'id': 12, 'title': 'Clip 1: Walking in the Spirit', 'kind': 'clip', 'archived': False},
        {'id': 13, 'title': 'Clip 2: Walking in the Spirit', 'kind': 'clip', 'archived': False}],
        'notes': [], 'updated_at': iso(-1), 'finished_at': iso(-1)},
    'failed': {'state': 'failed', 'step': 'drafts', 'steps': 2, 'error': 'The AI service refused the key. Check it in Settings › Add-ons › AI drafts', 'updated_at': iso(-1)},
}
state = {'s': 'none', 'ran': 0}


def rev(body, part):
    return [{'rev': 1, 'body': body, 'data': {'ai': {'part': part, 'recording_id': 1, 'job_id': 2, 'model': 'anthropic'}}, 'media_id': None, 'thumbnail_id': None,
             'approved': False, 'approved_at': None, 'approved_by': None, 'author_kind': 'addon', 'created_at': iso(-1)}]


def content():
    if state['s'] != 'done':
        return []
    return [{'id': m['id'], 'title': m['title'], 'kind': 'post', 'media_id': None, 'series_id': None, 'created_at': iso(-1), 'latest_rev': 1,
             'latest_approved_rev': None, 'archived_at': None, 'revisions': rev('“Walk by the Spirit, and you will not carry out the desire of the flesh.”', 'clip' if 'Clip' in m['title'] else 'video')}
            for m in STATES['done']['made']]


def handle(route):
    path = route.request.url.split('?')[0]
    method = route.request.method
    if path.endswith('/api/auth/me'):
        body = {'email': 'a@b.c', 'name': 'Ana', 'role': 'owner', 'org': {'id': 1, 'slug': 'o', 'name': 'Grace Chapel', 'timezone': 'America/New_York', 'church': {'service_name': 'Weekly service', 'service_day': 6, 'service_time': '11:00', 'study_name': 'Study', 'study_day': 2, 'study_time': '19:00', 'speaker': '', 'default_privacy': 'public', 'saved': False}},
                'permissions': ['library.write', 'jobs.create', 'jobs.read', 'content.write', 'content.approve', 'schedule.edit']}
    elif path.endswith('/api/postplan/run') and method == 'POST':
        state['ran'] += 1
        if state['ran'] == 1:  # first try: nothing to write with yet, said at once
            return route.fulfill(status=409, content_type='application/json', body=json.dumps({'detail': 'The AI drafts add-on has no AI key yet. Add one in Settings › Add-ons › AI drafts, or in Settings › AI providers › Writing'}))
        state['s'] = 'waiting'
        body = STATES['waiting']
    elif path.endswith('/api/postplan/services'):
        body = [{**SVC, **STATES[state['s']]}]
    elif path.endswith('/api/content'):
        body = content()
    elif path.endswith('/api/jobs/kinds'):
        body = ['transcribe', 'draft', 'clip']
    elif '/api/content/' in path:
        body = next((c for c in content() if path.endswith(f"/{c['id']}")), {})
    elif path.endswith(('/api/alerts', '/api/series', '/api/designs', '/api/bin', '/api/channels', '/api/calendar', '/api/library', '/api/jobs')):
        body = []
    elif path.endswith('/api/getstarted'):
        body = {'steps': [], 'done': 0, 'total': 0}
    else:
        body = {'feeds': [], 'keys': [], 'missed': [], 'schedules': [], 'receiving': [], 'next': None, 'enabled': False, 'can_manage': False, 'broadcast': None, 'items': [], 'alerts': [], 'files': [], 'folders': []}
    route.fulfill(status=200, content_type='application/json', body=json.dumps(body))


def shot(page, name):
    if SHOTS:
        page.wait_for_timeout(400)
        page.screenshot(path=str(SHOTS / f'{name}.png'))


srv = subprocess.Popen(['./node_modules/.bin/vite', 'preview', '--host', '127.0.0.1', '--port', str(PORT), '--strictPort'], cwd=ROOT, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
try:
    for _ in range(100):
        try: urllib.request.urlopen(f'http://127.0.0.1:{PORT}/', timeout=.3); break
        except Exception: time.sleep(.1)
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=CHROME if os.path.exists(CHROME) else None, headless=True)
        for name, vp in (('phone', {'width': 390, 'height': 844}), ('desktop', {'width': 1280, 'height': 860})):
            state.update(s='none', ran=0)
            ctx = browser.new_context(viewport=vp, device_scale_factor=2)
            page = ctx.new_page(); page.set_default_timeout(8000); page.route('**/api/**', handle)
            errors = []; page.on('pageerror', lambda e: errors.append(str(e)))
            page.goto(f'http://127.0.0.1:{PORT}/'); page.wait_for_timeout(1000)
            page.locator('nav').get_by_text('Posts').first.click(); page.wait_for_timeout(600)
            assert page.locator('[data-testid=writing-now]').count() == 0
            page.get_by_role('button', name='Make posts from a service').first.click()
            sheet = page.locator('.sheet').last
            sheet.get_by_role('button', name='Make posts').click()  # refused at once, with what to do
            page.wait_for_selector('text=has no AI key yet'); shot(page, f'1-says-what-is-missing-{name}')
            page.wait_for_selector('.toast', state='detached', timeout=12000)  # let the toast go
            sheet.get_by_role('button', name='Make posts').click()
            page.wait_for_selector('[data-testid=plan-progress]')
            page.wait_for_selector('.toast', state='detached', timeout=12000)
            text = sheet.locator('[data-testid=plan-progress]').inner_text()
            assert 'Step 1 of 2 · Transcript' in text and 'may be stopped' in text, text
            shot(page, f'2-waiting-with-a-reason-{name}')
            state['s'] = 'listening'; page.wait_for_timeout(4600)
            assert sheet.locator('[role=progressbar]').get_attribute('aria-valuenow') == '42'
            assert 'Transcribing part 7 of 16 · 42% · on vps' in sheet.locator('[data-testid=plan-progress]').inner_text()
            shot(page, f'3-transcribing-{name}')
            page.keyboard.press('Escape'); page.wait_for_timeout(400)
            if page.locator('.sheet').count():
                page.locator('.sheet').last.get_by_role('button', name='Close').first.click(); page.wait_for_timeout(300)
            state['s'] = 'writing'; page.wait_for_timeout(4600)
            strip = page.locator('[data-testid=writing-now]')
            assert 'Step 2 of 2 · Writing the posts' in strip.inner_text() and 'Writing the study notes' in strip.inner_text()
            shot(page, f'4-board-writing-now-{name}')
            state['s'] = 'done'; page.wait_for_timeout(4600)
            assert 'Wrote 3 drafts: 1 video title, 2 clips' in strip.inner_text(), strip.inner_text()
            assert page.get_by_text('Clip 2: Walking in the Spirit').count() >= 2  # in the strip and on the board, without a reload
            shot(page, f'5-done-drafts-on-board-{name}')
            strip.get_by_role('button', name='Clip 1: Walking in the Spirit').click(); page.wait_for_timeout(500)
            assert page.locator('.sheet').count() >= 1, errors
            page.keyboard.press('Escape'); page.wait_for_timeout(300)
            state['s'] = 'failed'; page.reload(); page.wait_for_timeout(1500)
            assert 'Writing the posts stopped: The AI service refused the key' in page.locator('[data-testid=writing-now]').inner_text()
            shot(page, f'6-stopped-with-why-{name}')
            assert page.evaluate('document.documentElement.scrollWidth') <= vp['width'] + 1
            assert not errors, errors
            ctx.close()
        browser.close()
    print('ok')
finally:
    srv.terminate()
