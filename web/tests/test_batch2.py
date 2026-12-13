"""Batch 2 in a real browser against the built app (API faked): the four-step Schedule a service wizard (recording, title
and description written from the transcript, an open date, last week's thumbnail, Approve and schedule), a post's
preview in each feed, a quote post's picture maker, and quote and reminder cards on the board.
Run after `npm run build`:  python tests/test_batch2.py [screenshot_dir]"""
import json, os, shutil, subprocess, sys, time, urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
SHOTS = Path(sys.argv[1]) if len(sys.argv) > 1 else None
CHROME = os.environ.get('CHROME') or '/opt/pw-browsers/chromium'
PORT = 17911
at = lambda d: (datetime.now(timezone.utc) + timedelta(days=d)).isoformat()
CHURCH = {'service_name': 'Sunday service', 'service_day': 6, 'service_time': '11:00', 'study_name': 'Study', 'study_day': 2, 'study_time': '19:00', 'speaker': 'Pastor Ana', 'default_privacy': 'public', 'saved': True}


def jpeg(size, c0, c1):
    if not shutil.which('ffmpeg'):
        return bytes.fromhex('ffd8ffe000104a46494600010100000100010000ffdb004300' + '01' * 64 + 'ffc0000b080001000101011100ffc4001400010000000000000000000000000000000affda0008010100003f00d2cf20ffd9')
    return subprocess.run(['ffmpeg', '-hide_banner', '-loglevel', 'error', '-f', 'lavfi', '-i', f'gradients=s={size}:c0={c0}:c1={c1}:seed=4', '-frames:v', '1', '-f', 'image2pipe', '-vcodec', 'mjpeg', 'pipe:1'], check=True, capture_output=True).stdout


WIDE, SQUARE = jpeg('1280x720', '0x15264d', '0xc2783a'), jpeg('1080x1080', '0x2a1a4d', '0xe0a85a')


def R(rev, approved, body='', title=None, thumb=None, media=None, data=None, made=-1):
    return {'rev': rev, 'body': body, 'title': title, 'approved': approved, 'author_kind': 'person', 'created_at': at(made), 'author_name': 'Ana', 'approved_by': 1 if approved else None,
            'approved_at': at(made) if approved else None, 'data': data or {}, 'media_id': media, 'thumbnail_id': thumb, 'upcoming_thumbnail_mode': 'custom' if thumb else 'leave_unchanged', 'replay_thumbnail_id': None}


QUOTE = 'When fear knocks, let faith answer the door. God is not finished with you yet.'
CAPTION = 'When fear knocks, let faith answer the door. 🚪\n\nGod is not finished with you yet. Join us Sunday at 11 AM and bring a friend who needs to hear it.\n\n#Faith #Hope #GraceChapel'


def state():
    return {
        'content': [
            {'id': 1, 'title': 'sunday-service-final.mp4', 'kind': 'broadcast', 'media_id': 5, 'series_id': None, 'created_at': at(-1), 'latest_rev': 1, 'revisions': [R(1, False)], 'latest_approved_rev': None, 'archived_at': None, 'airs': {'state': 'none'}},
            {'id': 2, 'title': 'Faith that works', 'kind': 'broadcast', 'media_id': 6, 'series_id': 3, 'created_at': at(-9), 'latest_rev': 1, 'revisions': [R(1, True, 'Last week.', thumb=77, made=-9)], 'latest_approved_rev': 1, 'archived_at': None},
            {'id': 3, 'title': 'Quote: When fear knocks, let faith answer…', 'kind': 'post', 'media_id': None, 'series_id': None, 'created_at': at(-1), 'latest_rev': 1, 'latest_approved_rev': None, 'archived_at': None,
             'revisions': [R(1, False, CAPTION, data={'ai': {'part': 'quote', 'quote': QUOTE, 'start': 1242, 'recording_id': 6}})]},
            {'id': 4, 'title': 'Reminder: Sunday service', 'kind': 'post', 'media_id': None, 'series_id': None, 'created_at': at(-1), 'latest_rev': 1, 'latest_approved_rev': None, 'archived_at': None,
             'revisions': [R(1, False, 'Fear knocked all week? Sunday at 11 AM we finish the message. Come as you are.', data={'ai': {'part': 'reminder', 'hook': 'Fear knocked all week?', 'next_service': 'Sunday service, Sunday, December 6 at 11:00 AM'}})]},
        ],
        'series': [{'id': 3, 'name': 'Sunday service', 'weekday': 6, 'time': '11:00', 'destinations': [1, 2], 'privacy': 'public', 'active': True, 'kind': 'service', 'one_date': None, 'default_title': 'Sunday service', 'default_speaker': 'Pastor Ana',
                    'default_description': None, 'recording_cadence': 'off', 'tagged': [2], 'slots': [
                        {'id': 31, 'details_key': 'plan-31', 'series_id': 3, 'scheduled_at': at(4), 'status': 'open', 'entry_id': None, 'note': None, 'title': None, 'default_title': 'Sunday service', 'speaker': 'Pastor Ana', 'description': None},
                        {'id': 32, 'series_id': 3, 'scheduled_at': at(11), 'status': 'open', 'entry_id': None, 'note': None, 'title': None, 'default_title': 'Sunday service', 'speaker': 'Pastor Ana', 'description': None}]}],
        'channels': [
            {'id': 1, 'provider': 'youtube', 'name': 'Grace YouTube', 'status': 'connected', 'removed': False, 'has_login': True, 'external_id': 'x', 'external_name': 'Grace Chapel', 'last_error': None, 'last_checked_at': at(-1)},
            {'id': 2, 'provider': 'facebook', 'name': 'Grace Chapel', 'status': 'connected', 'removed': False, 'has_login': True, 'external_id': 'y', 'external_name': 'Grace Chapel', 'last_error': None, 'last_checked_at': at(-1)},
            {'id': 4, 'provider': 'instagram', 'name': 'gracechapel', 'status': 'connected', 'removed': False, 'has_login': True, 'external_id': 'z', 'external_name': 'gracechapel', 'last_error': None, 'last_checked_at': at(-1)},
        ],
    }


S = state(); CALLS = []
DESCRIBED = {'task': 'describe', 'brand_rev': 2,
             'source': {'rev': 1, 'video_id': 5, 'recording_id': 5, 'recording': 'Sunday service', 'transcript_id': 22,
                        'included': 34, 'omitted': 2, 'truncated': False, 'fingerprint': 'abc',
                        'evidence': [{'start': 20, 'end': 29, 'text': 'When fear knocks, let faith answer the door.'}]}, 'titles': ['Let Faith Answer the Door', 'The Power That Lives in You', 'When Fear Knocks'],
             'text': 'From Acts 2, Pastor Ana shows how the same power that raised Christ lives in you, and what to do when fear knocks.\n\nWatch, then take one step of faith this week.',
             'gaps': [], 'avoid': [], 'tags': ['#Faith', '#Acts'], 'ai': {'configured': True, 'over_cap': False, 'spent': 0.02, 'monthly_cap': 2}}


from review_fixture import review_view


def handle(route, req):
    path, m = req.url.split('?')[0], req.method
    c = lambda i: next(x for x in S['content'] if x['id'] == i)
    if '/file' in path and '/api/library/' in path:
        return route.fulfill(status=200, content_type='image/jpeg', body=SQUARE if '/api/library/90/' in path else WIDE)
    if path.endswith('/api/auth/me'):
        body = {'email': 'a@b.c', 'name': 'Ana', 'role': 'owner', 'org': {'id': 1, 'slug': 'o', 'name': 'Grace Chapel', 'timezone': 'America/New_York', 'church': CHURCH},
                'permissions': ['content.write', 'content.approve', 'schedule.edit', 'library.write', 'channels.manage', 'jobs.create']}
    elif path.endswith('/api/postai/status'):
        body = {'configured': True, 'over_cap': False, 'spent': 0.02, 'monthly_cap': 2, 'brand_rev': 2, 'platforms': ['facebook', 'instagram', 'youtube'], 'goals': [], 'hows': []}
    elif path.endswith('/api/postai') and m == 'POST':
        CALLS.append(('postai', json.loads(req.post_data)['task'])); body = DESCRIBED
    elif path.endswith('/covers') and m == 'PUT':
        b = json.loads(req.post_data); CALLS.append(('covers', b['upcoming_thumbnail_id']))
        x = c(int(path.split('/')[-2])); last = x['revisions'][-1]
        x['revisions'].append({**R(last['rev'] + 1, False, last['body'], last['title'], thumb=b['upcoming_thumbnail_id'])}); x['latest_rev'] += 1; body = x
    elif path.endswith('/revisions') and m == 'POST':
        b = json.loads(req.post_data); x = c(int(path.split('/')[-2])); last = x['revisions'][-1]
        CALLS.append(('edit', b.get('title'), b['body'][:20]))
        x['revisions'].append(R(last['rev'] + 1, False, b['body'], b.get('title', last['title']), thumb=last['thumbnail_id'], media=b.get('media_id', last['media_id'])))
        x['latest_rev'] += 1; body = x
    elif '/approve' in path:
        x = c(int(path.split('/')[-4])); rev = int(path.split('/')[-2]); CALLS.append(('approve', x['id'], rev))
        x['revisions'][-1]['approved'] = True; x['latest_approved_rev'] = rev; body = x
    elif path.endswith('/use') and m == 'POST':
        b = req.post_data_json
        CALLS.append(('use', int(path.split('/')[-2]), b))
        x = c(b['content_id'])
        x['revisions'][-1]['approved'] = True
        x['latest_approved_rev'] = b['expected_rev']
        body = {**S['series'][0]['slots'][0], 'status': 'filled'}
    elif path.endswith('/api/services/1/airs'): body = review_view(c(1))
    elif path.endswith('/api/content'): body = S['content']
    elif path.endswith('/api/series'): body = S['series']
    elif path.endswith('/api/channels'): body = S['channels']
    elif path.endswith('/api/channels/providers'): body = [{'key': 'youtube', 'live': True, 'label': 'YouTube'}, {'key': 'facebook', 'live': True, 'label': 'Facebook'}, {'key': 'instagram', 'live': False, 'label': 'Instagram'}]
    elif path.endswith('/api/studio/images'): body = {'configured': True, 'key_tail': 'abcd', 'base_url': '', 'model': 'gpt-image-1', 'no_faces': True, 'monthly_cap': 60, 'used': 3, 'max_count': 4}
    elif path.endswith('/api/studio/brand'): body = {'colors': {'primary': '#1d3a6b', 'accent': '#e0a85a', 'light': '#f6efe2', 'dark': '#101a2e'}, 'heading_font': 'Bodoni Moda', 'body_font': 'Hanken Grotesk', 'logo_media_id': None, 'saved': True, 'updated_at': None}
    elif path.endswith('/api/getstarted'): body = {'steps': [], 'done': 0, 'total': 0}
    elif path.endswith(('/api/library', '/api/alerts', '/api/calendar', '/api/designs', '/api/bin', '/api/plans', '/api/studio/templates', '/api/postplan/services', '/api/jobs')): body = []
    else: body = {'feeds': [], 'keys': [], 'missed': [], 'schedules': [], 'receiving': [], 'next': None, 'enabled': False, 'can_manage': False, 'broadcast': None, 'items': [], 'alerts': [], 'kinds': [], 'state': 'none'}
    route.fulfill(status=200, content_type='application/json', body=json.dumps(body))


def shot(page, name, el=None):
    if SHOTS:
        page.wait_for_timeout(350)
        (el or page).screenshot(path=str(SHOTS / f'{name}.png'))


srv = subprocess.Popen(['./node_modules/.bin/vite', 'preview', '--host', '127.0.0.1', '--port', str(PORT), '--strictPort'], cwd=ROOT, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
try:
    for _ in range(100):
        try: urllib.request.urlopen(f'http://127.0.0.1:{PORT}/', timeout=.3); break
        except Exception: time.sleep(.1)
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=CHROME if os.path.exists(CHROME) else None, headless=True)
        for name, vp, scheme in (('phone', {'width': 390, 'height': 844}, 'light'), ('phone', {'width': 390, 'height': 844}, 'dark'), ('desktop', {'width': 1280, 'height': 900}, 'light')):
            tag = f'{name}-{scheme}'
            S.clear(); S.update(state()); CALLS.clear()
            ctx = browser.new_context(viewport=vp, device_scale_factor=2, color_scheme=scheme)
            page = ctx.new_page(); page.set_default_timeout(6000); page.route('**/api/**', handle)
            errs = []; page.on('pageerror', lambda e: errs.append(e.stack[:600]))
            page.goto(f'http://127.0.0.1:{PORT}/'); page.wait_for_timeout(1000)
            page.locator('nav.nav').get_by_role('button', name='Services').first.click(); page.wait_for_timeout(500)

            # ---- the wizard ----
            page.get_by_role('button', name='Schedule a service').first.click()
            sheet = page.locator('.sheet'); sheet.wait_for()
            assert 'Step 1 of 4' in sheet.inner_text()
            assert sheet.get_by_role('button', name='Continue').is_disabled()
            shot(page, f'1-wizard-recording-{tag}')
            sheet.get_by_role('button', name='sunday-service-final.mp4').click()
            sheet.get_by_role('button', name='Continue').click()
            assert 'Step 2 of 4' in sheet.inner_text()
            assert sheet.get_by_role('button', name='Continue').is_disabled()  # no date yet
            sheet.locator('.wz-date').first.click()
            assert sheet.get_by_label('Title').input_value() == 'Sunday service'  # the date's own title replaces the file name
            sheet.get_by_role('button', name='Write from the transcript').click(); page.wait_for_timeout(400)
            assert ('postai', 'describe') in CALLS
            sheet.get_by_text('Check the original words (1)').click()
            sheet.get_by_role('button', name='0:20').click()
            assert sheet.locator('audio').get_attribute('src') == '/api/library/5/file?inline=true#t=20,29'
            shot(page, f'sources-{tag}')
            sheet.get_by_role('button', name='Let Faith Answer the Door', exact=True).click()
            sheet.get_by_role('button', name='Undo title').click()
            assert sheet.get_by_label('Title').input_value() == 'Sunday service'
            sheet.get_by_role('button', name='Let Faith Answer the Door', exact=True).click()
            sheet.get_by_role('button', name='Use this description').click()
            sheet.get_by_role('button', name='Undo description').click()
            assert sheet.locator('textarea').first.input_value() == ''
            sheet.get_by_role('button', name='Use this description').click()
            assert sheet.get_by_label('Title').input_value() == 'Let Faith Answer the Door'
            assert sheet.get_by_label('Description').input_value().startswith('From Acts 2') and '#Faith #Acts' in sheet.get_by_label('Description').input_value()
            assert page.evaluate('document.documentElement.scrollWidth <= window.innerWidth')
            shot(page, f'2-wizard-details-{tag}')
            sheet.get_by_role('button', name='Continue').click(); page.wait_for_timeout(400)
            assert ('edit', 'Let Faith Answer the Door', 'From Acts 2, Pastor ') in CALLS, CALLS
            assert 'Step 3 of 4' in sheet.inner_text()
            sheet.get_by_role('button', name="Use last week's").click(); page.wait_for_timeout(400)
            assert ('covers', 77) in CALLS
            shot(page, f'3-wizard-thumbnail-{tag}')
            sheet.get_by_role('button', name='Continue').click()
            assert 'Step 4 of 4' in sheet.inner_text() and 'Let Faith Answer the Door' in sheet.inner_text()
            sheet.get_by_test_id('airs-preview').wait_for()
            assert 'Revision 3' in sheet.inner_text()
            shot(page, f'4-wizard-review-{tag}')
            sheet.get_by_role('button', name='Approve and schedule').click(); page.wait_for_timeout(700)
            assert not any(row[0] == 'approve' for row in CALLS)
            assert CALLS[-1] == ('use', 31, {'content_id': 1, 'expected_key': 'plan-31', 'expected_rev': 3,
                                             'approve': True, 'review_key': 'review-1-3', 'timings_checked': False}), CALLS

            # ---- a quote post: its preview and its picture ----
            page.wait_for_timeout(500)
            for _ in range(3):
                if page.locator('.sheet').count(): page.keyboard.press('Escape'); page.wait_for_timeout(300)
            page.locator('nav.nav').get_by_role('button', name='Posts').first.click(); page.wait_for_timeout(500)
            board = page.locator('main')
            assert 'Quote' in board.inner_text() and 'Reminder' in board.inner_text()
            shot(page, f'5-board-{tag}')
            page.get_by_text('When fear knocks, let faith answer the door.', exact=False).first.click()
            sheet = page.locator('.sheet'); sheet.wait_for()
            pv = sheet.locator('[aria-label="Preview"]'); pv.scroll_into_view_if_needed()
            assert pv.locator('[data-testid="preview-facebook"]').count() == 1 and 'See more' not in pv.inner_text()  # short enough for Facebook
            pv.get_by_role('tab', name='Instagram').click()
            assert 'Instagram needs a picture' in pv.inner_text() and 'more' in pv.inner_text()
            shot(page, f'6-preview-instagram-{tag}', pv)
            sheet.get_by_role('button', name='Make a picture').first.click(); page.wait_for_timeout(1500)
            maker = page.locator('.pp').first
            assert 'Quote card' in page.locator('.sheet').last.inner_text()
            page.locator('.pp-looks').first.scroll_into_view_if_needed(); page.wait_for_timeout(800)
            shot(page, f'7-picture-maker-{tag}')
            maker.get_by_role('button', name='Portrait 4:5').click(); page.wait_for_timeout(800)
            page.locator('.pp-looks').first.scroll_into_view_if_needed()
            shot(page, f'8-picture-portrait-{tag}')
            assert page.evaluate('document.documentElement.scrollWidth <= window.innerWidth')
            assert not errs, errs
            ctx.close()
        browser.close()
    print('ok')
finally:
    srv.terminate()
