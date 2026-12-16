"""Browser contract test using synthetic intercepted APIs; never connects to a real service."""
import json, os, subprocess, time, urllib.request
from pathlib import Path
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
CHROME = os.environ.get('CHROME') or os.path.expanduser('~/.cache/ms-playwright/chromium-1248/chrome-linux64/chrome')
p = subprocess.Popen(['./node_modules/.bin/vite', '--host', '127.0.0.1', '--port', '17893', '--strictPort'], cwd=ROOT, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
revision = {'rev': 3, 'body': 'Synthetic', 'data': {}, 'media_id': None, 'thumbnail_id': 1, 'upcoming_thumbnail_mode': 'custom', 'thumbnail_default_version': None, 'replay_thumbnail_id': 2, 'replay_thumbnail_intent': 'draft_only', 'author_kind': 'person', 'created_at': '', 'approved': False, 'approved_by': None, 'approved_at': None}
content = {'id': 7, 'kind': 'broadcast', 'title': 'Fixture', 'media_id': 9, 'series_id': None, 'created_at': '', 'archived_at': None, 'latest_rev': 3, 'latest_approved_rev': None, 'revisions': [revision]}
media = [{'id': i, 'title': name, 'kind': 'image', 'filename': 'a.jpg', 'content_type': 'image/jpeg', 'size': 1, 'sha256': '', 'parent_id': None, 'created_at': '', 'design_id': None, 'keep': False, 'offloaded': False, 'restoring': False, 'moving': False} for i, name in [(1, 'First'), (2, 'Second')]]
settings = {'upcoming_thumbnail_id': 1, 'version': 4}
writes = []
conflict_cover = False
conflict_settings = False
conflict_create = True

def route_api(route):
    global conflict_cover, conflict_settings, conflict_create
    req = route.request
    path = req.url.split('/api/', 1)[1].split('?')[0]
    status = 200
    if path == 'workspace/draft':
        result = dict(version=0, value={}, updated_at=None) if req.method == 'GET' else dict(version=req.post_data_json['version'] + 1, value=req.post_data_json, updated_at=None)
    elif path == 'content' and req.method == 'GET': result = [content]
    elif path == 'content' and req.method == 'POST':
        body = req.post_data_json; writes.append((path, body))
        if conflict_create:
            conflict_create = False; settings.update(upcoming_thumbnail_id=1, version=6); status = 409; result = {'detail': 'stale'}
        else: result = content
    elif path == 'library' and req.method == 'GET': result = media + [{**media[0], 'id': 9, 'title': 'Recording', 'kind': 'recording', 'content_type': 'video/webm'}]
    elif path in ('designs', 'postplan/services') and req.method == 'GET': result = []
    elif path == 'postai/status' and req.method == 'GET': result = {'configured': False, 'can_write': False}
    elif path.startswith('library/') and path.endswith('/file'):
        return route.fulfill(status=200, content_type='image/svg+xml', body='<svg xmlns="http://www.w3.org/2000/svg" width="1280" height="720"><rect width="1280" height="720" fill="#172554"/><circle cx="1000" cy="300" r="180" fill="#c69a44"/><text x="100" y="360" fill="#fff6da" font-size="95">SYNTHETIC COVER</text></svg>')
    elif path == 'thumbnail-settings' and req.method == 'GET': result = settings
    elif path == 'thumbnail-settings' and req.method == 'PUT':
        body = req.post_data_json; writes.append((path, body))
        if conflict_settings:
            conflict_settings = False; settings.update(upcoming_thumbnail_id=2, version=5); status = 409; result = {'detail': 'stale'}
        else:
            assert body['expected_version'] == settings['version']
            settings.update(upcoming_thumbnail_id=body['upcoming_thumbnail_id'], version=settings['version'] + 1); result = settings
    elif path == 'content/7/covers' and req.method == 'PUT':
        body = req.post_data_json; writes.append((path, body))
        if conflict_cover:
            conflict_cover = False; revision['rev'] += 1; content['latest_rev'] += 1; status = 409; result = {'detail': 'stale'}
        else:
            assert body['expected_rev'] == revision['rev']
            if 'replay_thumbnail_id' in body: revision['replay_thumbnail_id'] = body['replay_thumbnail_id']
            if body.get('upcoming_mode') == 'custom': revision['thumbnail_id'] = body['upcoming_thumbnail_id']
            if body.get('upcoming_mode') == 'leave_unchanged': revision['thumbnail_id'] = None
            if body.get('upcoming_mode') == 'inherit':
                assert body['thumbnail_default_version'] == settings['version']
                revision['thumbnail_id'] = settings['upcoming_thumbnail_id']
            revision['rev'] += 1; content['latest_rev'] += 1; result = content
    else: raise AssertionError('Unexpected request: '+req.method+' '+path)
    route.fulfill(status=status, content_type='application/json', body=json.dumps(result))

try:
    for _ in range(100):
        try: urllib.request.urlopen('http://127.0.0.1:17893/tests/covers-flow.html', timeout=.3); break
        except Exception: time.sleep(.1)
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=CHROME if os.path.exists(CHROME) else None, headless=True)
        page = browser.new_page(viewport={'width': 390, 'height': 844})
        page.route('**/api/**', route_api)
        page.goto('http://127.0.0.1:17893/tests/covers-flow.html')
        card = page.locator('.cover-card').nth(1)
        card.get_by_role('button', name='Choose image').click()
        page.get_by_role('group', name='Choose image').get_by_role('button', name='First').click()
        assert not writes
        page.get_by_role('button', name='Use image').click()
        page.wait_for_function("!document.querySelector('[aria-label=\"Choose image\"]')")
        assert writes[-1] == ('content/7/covers', {'expected_rev': 3, 'replay_thumbnail_id': 1})
        assert revision['thumbnail_id'] == 1 and revision['replay_thumbnail_id'] == 1
        conflict_cover = True
        page.locator('.cover-card').first.get_by_role('button', name='Choose image').click()
        page.get_by_role('group', name='Choose image').get_by_role('button', name='Second').click()
        page.get_by_role('button', name='Use image').click()
        page.get_by_text('This draft or workspace default changed.', exact=False).wait_for()
        assert len(writes) == 2, 'conflict must not retry'
        page.locator('.cover-card').first.get_by_role('button', name='Choose image').click()
        page.get_by_role('group', name='Choose image').get_by_role('button', name='Second').click()
        page.get_by_role('button', name='Use image').click()
        page.wait_for_function("!document.querySelector('[aria-label=\"Choose image\"]')")
        assert writes[-1][1] == {'expected_rev': 5, 'upcoming_mode': 'custom', 'upcoming_thumbnail_id': 2}
        assert revision['thumbnail_id'] == 2 and revision['replay_thumbnail_id'] == 1
        page.locator('.cover-card').first.get_by_role('button', name='Clear').click()
        page.get_by_role('button', name='Use workspace default (v4)').wait_for()
        page.wait_for_timeout(100)
        assert writes[-1][1] == {'expected_rev': 6, 'upcoming_mode': 'leave_unchanged'} and revision['replay_thumbnail_id'] == 1
        page.get_by_role('button', name='Use workspace default (v4)').click()
        page.wait_for_timeout(100)
        assert writes[-1][1] == {'expected_rev': 7, 'upcoming_mode': 'inherit', 'thumbnail_default_version': 4} and revision['replay_thumbnail_id'] == 1
        page.locator('.cover-card').nth(1).get_by_role('button', name='Clear').click()
        page.wait_for_timeout(100)
        assert writes[-1][1] == {'expected_rev': 8, 'replay_thumbnail_id': None} and revision['thumbnail_id'] == 1
        section = page.get_by_role('region', name='Default thumbnail')
        conflict_settings = True
        section.get_by_role('button', name='Change').click()
        section.get_by_role('button', name='Second').click()
        with page.expect_response(lambda r: r.url.endswith('/api/thumbnail-settings') and r.request.method == 'GET') as updated:
            section.get_by_role('button', name='Use image').click()
        section.get_by_text('Someone else changed the default', exact=False).wait_for()
        assert len(writes) == 7 and writes[-1][1] == {'upcoming_thumbnail_id': 2, 'expected_version': 4}
        assert updated.value.json()['version'] == 5
        for width in (390, 1280):
            for theme in ('light', 'dark'):
                page.set_viewport_size({'width': width, 'height': 900})
                page.evaluate("theme => document.documentElement.setAttribute('data-theme', theme)", theme)
                page.wait_for_timeout(300)  # allow shared control color transitions to settle
                assert page.evaluate('document.documentElement.scrollWidth <= innerWidth'), f'overflow at {width} {theme}'
                if width == 390:
                    print(theme, 'button colors:', page.locator('.cover-card .btn').first.evaluate('(el) => [getComputedStyle(el).color, getComputedStyle(el).backgroundColor]'))
                page.screenshot(path=str(Path(os.environ.get('TMPDIR', '/tmp')) / f'urpost-covers-{width}-{theme}.png'), full_page=True)
        page.goto('http://127.0.0.1:17893/tests/new-draft.html')
        page.get_by_role('button', name='New post', exact=True).click()
        page.get_by_label('Type').select_option('broadcast')
        page.get_by_label('Title').fill('Synthetic broadcast')
        page.get_by_label('Text').fill('Synthetic text')
        page.get_by_label('Recording to play live').select_option('9')
        default_box = page.get_by_label('Use this default (version 5) for this draft')
        default_box.wait_for()
        assert default_box.is_checked(), 'A configured workspace default should apply to a new broadcast without another opt-in'
        page.get_by_role('button', name='Save draft').click()
        page.get_by_text('The workspace default changed.', exact=False).wait_for()
        assert writes[-1][1]['thumbnail_default_version'] == 5
        assert len(writes) == 8, 'create conflict must not retry'
        refreshed_box = page.get_by_label('Use this default (version 6) for this draft')
        assert not refreshed_box.is_checked(), 'Never replace the reviewed default after a version conflict without confirmation'
        refreshed_box.check()
        page.get_by_role('button', name='Save draft').click()
        page.wait_for_function("!document.querySelector('[aria-label=\"New content\"]')")
        assert writes[-1][1]['thumbnail_default_version'] == 6 and len(writes) == 9
        browser.close()
    print('PASS: slot isolation, conflict review, new draft version, responsive overflow (390/1280, light/dark)')
finally:
    p.terminate(); p.wait(timeout=10)
