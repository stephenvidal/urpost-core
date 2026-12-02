"""Templates kept apart from thumbnails, in a real browser against the built app (API faked, with state).
Use this template makes a thumbnail and leaves the template alone; a new template needs a second step and a name;
look-alike templates can be tidied into one; Edit template saves over the template.
Run after `npm run build`:  python tests/test_templates.py [screenshot_dir]"""
import json, os, re, subprocess, sys, time, urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
SHOTS = Path(sys.argv[1]) if len(sys.argv) > 1 else None
CHROME = os.environ.get('CHROME') or '/opt/pw-browsers/chromium'
PORT = 17899
PERMS = ['content.write', 'content.approve', 'schedule.edit', 'library.write', 'library.delete', 'library.settings', 'channels.manage']
DOCS = json.loads((Path(__file__).parent / 'template_docs.json').read_text())
iso = lambda d: (datetime.now(timezone.utc) + timedelta(days=d)).isoformat()


def retitle(doc, title):
    return {**doc, 'layers': [{**l, 'text': title} if l.get('slot') == 'title' else l for l in doc['layers']]}


def fresh():
    T = lambda i, name, doc, used, days: {'id': i, 'name': name, 'width': 1280, 'height': 720, 'doc': doc, 'created_by': 1, 'created_at': iso(-days),
                                          'updated_at': iso(-days), 'version': 1, 'used_by': used, 'can_change': True}
    return {
        'templates': [T(1, 'Sermon hero', DOCS['hero'], 3, 20), T(2, 'Sermon hero 2', retitle(DOCS['hero'], 'Grace upon grace'), 1, 9),
                      T(3, 'Sermon hero copy', retitle(DOCS['hero'], 'Faith that moves'), 0, 2), T(4, 'Poster', DOCS['poster'], 2, 5),
                      T(5, 'Big word', DOCS['bigword'], 0, 4)],
        'designs': [{'id': 11, 'name': 'Walking in the Spirit', 'width': 1280, 'height': 720, 'media_id': 21, 'version': 1, 'created_by': 1,
                     'created_at': iso(-3), 'updated_at': iso(-3), 'template_id': 1},
                    {'id': 12, 'name': 'Advent week 1', 'width': 1280, 'height': 720, 'media_id': 22, 'version': 1, 'created_by': 1,
                     'created_at': iso(-1), 'updated_at': iso(-1), 'template_id': 4}],
        'calls': [],
    }


S = fresh()
# Stand-in pictures for the saved thumbnails, only for screenshots ($THUMBS/21.png, 22.png); the test passes without them.
_T = Path(os.environ.get('THUMBS', '/nonexistent'))
PICS = {i: (_T / f'{i}.png').read_bytes() for i in (21, 22) if (_T / f'{i}.png').exists()}


def alike():
    return [[3, 2, 1]] if all(any(t['id'] == i for t in S['templates']) for i in (1, 2, 3)) else []


def handle(route):
    req = route.request; path = req.url.split('?')[0]; m = req.method
    status = 200
    if path.endswith('/api/auth/me'):
        body = {'email': 'a@b.c', 'name': 'Ana', 'role': 'owner', 'org': {'id': 1, 'slug': 'o', 'name': 'Realms of Revelation', 'timezone': 'America/New_York', 'church': {'service_name': 'Sunday service', 'service_day': 6, 'service_time': '11:00', 'study_name': 'Bible study', 'study_day': 2, 'study_time': '19:00', 'speaker': 'Bishop Curtis', 'default_privacy': 'public', 'saved': True}}, 'permissions': PERMS}
    elif path.endswith('/api/studio/templates/alike'): body = alike()
    elif path.endswith('/api/studio/templates/merge'):
        b = json.loads(req.post_data); S['calls'].append(('merge', b))
        S['templates'] = [t for t in S['templates'] if t['id'] not in b['remove']]
        body = {'kept': next(t for t in S['templates'] if t['id'] == b['keep']), 'removed': b['remove']}
    elif re.search(r'/api/studio/templates/\d+$', path) and m == 'PUT':
        tid = int(path.rsplit('/', 1)[1]); b = json.loads(req.post_data); S['calls'].append(('update', tid, b))
        t = next(t for t in S['templates'] if t['id'] == tid)
        t.update({k: v for k, v in b.items() if k in ('name', 'doc')}); t['version'] += 1
        body = t
    elif path.endswith('/api/studio/templates') and m == 'POST':
        b = json.loads(req.post_data); S['calls'].append(('create', b['name']))
        t = {'id': 99, 'name': b['name'], 'width': 1280, 'height': 720, 'doc': b['doc'], 'created_by': 1, 'created_at': iso(0), 'updated_at': iso(0), 'version': 1, 'used_by': 0, 'can_change': True}
        S['templates'].insert(0, t); body = t; status = 201
    elif path.endswith('/api/studio/templates'): body = S['templates']
    elif path.endswith('/api/designs') and m == 'POST':
        form = req.post_data_buffer.decode('utf-8', 'replace')
        tid = re.search(r'name="template_id"\r\n\r\n(\d+)', form)
        name = re.search(r'name="name"\r\n\r\n([^\r]*)', form).group(1)
        S['calls'].append(('design', name, int(tid.group(1)) if tid else None))
        d = {'id': 13, 'name': name, 'width': 1280, 'height': 720, 'media_id': None, 'version': 1, 'created_by': 1, 'created_at': iso(0), 'updated_at': iso(0), 'template_id': int(tid.group(1)) if tid else None, 'doc': DOCS['hero']}
        S['designs'].insert(0, d); body = d; status = 201
    elif path.endswith('/api/designs'): body = S['designs']
    elif path.endswith('/api/studio/brand'): body = {'colors': {'primary': '#15264d', 'accent': '#e2b45c', 'light': '#f6f1e7', 'dark': '#0d1630'}, 'heading_font': 'bricolage', 'body_font': 'instrument', 'logo_media_id': None, 'saved': True, 'updated_at': iso(-1)}
    elif re.search(r'/api/bin/template/\d+/restore$', path): body = {'ok': True}
    elif re.search(r'/api/library/\d+/file$', path):
        pic = PICS.get(int(path.split('/')[-2]))
        return route.fulfill(status=200, content_type='image/png', body=pic) if pic else route.fulfill(status=404, body='')
    elif path.endswith(('/api/content', '/api/calendar', '/api/channels', '/api/library', '/api/alerts', '/api/series', '/api/channels/providers', '/api/bin', '/api/jobs', '/api/jobs/kinds')): body = []
    elif path.endswith('/api/library/limits'): body = {'upload_limit_mb': 4096, 'default_mb': 4096, 'custom': False, 'free_mb': 50000, 'reserve_mb': 2000}
    elif path.endswith('/api/getstarted'): body = {'steps': [], 'done': 0, 'total': 0}
    else: body = {'feeds': [], 'keys': [], 'missed': [], 'schedules': [], 'receiving': [], 'next': None, 'enabled': False, 'can_manage': False, 'broadcast': None, 'items': [], 'alerts': []}
    route.fulfill(status=status, content_type='application/json', body=json.dumps(body))


srv = subprocess.Popen(['./node_modules/.bin/vite', 'preview', '--host', '127.0.0.1', '--port', str(PORT), '--strictPort'], cwd=ROOT, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
try:
    for _ in range(100):
        try: urllib.request.urlopen(f'http://127.0.0.1:{PORT}/', timeout=.3); break
        except Exception: time.sleep(.1)
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=CHROME if os.path.exists(CHROME) else None, headless=True)
        for name, vp in (('phone', {'width': 390, 'height': 844}), ('desktop', {'width': 1280, 'height': 800})):
            S.clear(); S.update(fresh())
            ctx = browser.new_context(viewport=vp, device_scale_factor=2 if name == 'phone' else 1)
            page = ctx.new_page(); page.set_default_timeout(6000); page.route('**/api/**', handle)
            errors = []; page.on('pageerror', lambda e: errors.append(e.stack[:600]))
            page.goto(f'http://127.0.0.1:{PORT}/'); page.wait_for_selector('nav.nav')
            shot = lambda n: SHOTS and (page.wait_for_timeout(700), page.screenshot(path=str(SHOTS / f'{n}-{name}.png')))
            wide = lambda: page.evaluate('document.documentElement.scrollWidth <= window.innerWidth')
            # 1. Studio opens on Thumbnails: what was made, apart from templates and files
            page.locator('nav.nav').get_by_role('button', name='Studio').first.click(force=True); page.wait_for_timeout(500)
            assert page.get_by_role('button', name='Thumbnails', exact=True).get_attribute('aria-pressed') == 'true'
            body = page.locator('main').inner_text()
            assert 'Walking in the Spirit' in body and 'From “Sermon hero”' in body and 'From “Poster”' in body, body
            assert wide(), 'sideways scroll on Thumbnails'
            shot('1-thumbnails')
            # 2. Templates: one place, with the three look-alikes called out
            page.get_by_role('button', name='Templates', exact=True).click(); page.wait_for_timeout(500)
            assert page.get_by_text('3 templates look alike').count() == 1
            assert wide(), 'sideways scroll on Templates'
            shot('2-templates')
            # 3. A template's sheet: Use this template first, Edit template second
            page.locator('.tpl-tile', has_text='Poster').click(); page.wait_for_selector('.sheet')
            sheet = page.locator('.sheet').inner_text()
            assert sheet.index('Use this template') < sheet.index('Edit template'), sheet
            shot('3-template-sheet')
            # 4. Use this template: a thumbnail, clearly marked, saved with the template's id; no template is written
            page.get_by_role('button', name='Use this template').click(); page.wait_for_selector('.studio-context')
            assert 'Made from the template “Poster”' in page.locator('.studio-context').inner_text()
            assert page.locator('.studio-top .btn.primary').inner_text().strip().startswith('Save')
            shot('4-designer-thumbnail')
            page.locator('.studio-top .btn.primary').click(); page.wait_for_timeout(1500)
            assert S['calls'] and S['calls'][-1][0] == 'design' and S['calls'][-1][2] == 4, S['calls']
            assert not [c for c in S['calls'] if c[0] in ('create', 'update')], S['calls']
            # 5. Save as a new template asks first, names it, and points at the look-alike
            page.get_by_role('button', name='Template options').click(); page.wait_for_selector('.studio-menu')
            assert 'Update “Poster”' in page.locator('.studio-menu').inner_text()
            shot('5-template-menu')
            page.get_by_role('menuitem', name=re.compile('Save as a new template')).click(); page.wait_for_selector('[aria-label="Save another template?"]')
            dlg = page.locator('[aria-label="Save another template?"]')
            dlg.get_by_label('Name of the new template').fill('poster')
            page.wait_for_timeout(200)
            assert 'already a template called “Poster”' in dlg.inner_text() and dlg.get_by_role('button', name='Yes, save a new template').is_disabled()
            dlg.get_by_label('Name of the new template').fill('Poster for Advent')
            page.wait_for_timeout(200)
            assert 'looks a lot like “Poster”' in dlg.inner_text(), dlg.inner_text()
            shot('6-confirm-new-template')
            dlg.get_by_role('button', name='Cancel').click()
            assert not [c for c in S['calls'] if c[0] == 'create'], S['calls']
            page.get_by_role('button', name='Close', exact=True).first.click(); page.wait_for_timeout(500)
            # 6. Tidy up the look-alikes: keep the most used, remove the others
            page.get_by_role('button', name='Tidy up').click(); page.wait_for_selector('.tidy-grid')
            assert page.locator('.tidy-card.keep').inner_text().startswith('Sermon hero\n') or 'Sermon hero' in page.locator('.tidy-card.keep').inner_text()
            assert wide(), 'sideways scroll on Tidy up'
            shot('7-tidy-up')
            page.get_by_role('button', name=re.compile(r'Keep “Sermon hero” and remove 2')).click(); page.wait_for_timeout(800)
            assert ('merge', {'keep': 1, 'remove': [3, 2]}) in S['calls'] or ('merge', {'keep': 1, 'remove': [2, 3]}) in S['calls'], S['calls']
            assert page.get_by_text('look alike').count() == 0
            # 7. Edit template changes the template itself, in place
            page.locator('.tpl-tile', has_text='Sermon hero').click(); page.wait_for_selector('.sheet')
            page.get_by_role('button', name='Edit template').click(); page.wait_for_selector('.studio-context.template')
            assert "changing the template itself" in page.locator('.studio-context').inner_text()
            page.get_by_label('Template name').fill('Sermon hero bold')
            assert page.locator('.studio-top .btn.primary').inner_text().strip().startswith('Update')
            shot('8-designer-template')
            page.locator('.studio-top .btn.primary').click(); page.wait_for_timeout(800)
            ups = [c for c in S['calls'] if c[0] == 'update']
            assert ups and ups[-1][1] == 1 and ups[-1][2]['name'] == 'Sermon hero bold' and ups[-1][2]['version'] == 1, S['calls']
            assert not [c for c in S['calls'] if c[0] == 'create'], S['calls']
            assert not errors, errors
            ctx.close()
        browser.close()
    print('ok')
finally:
    srv.terminate()
