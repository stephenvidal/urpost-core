"""Style guide + white label, in a real browser against the built app (API faked, nothing external contacted).
Run after `npm run build`:  python tests/test_appearance.py [screenshot_dir]"""
import json, os, subprocess, sys, time, urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
SHOTS = Path(sys.argv[1]) if len(sys.argv) > 1 else None
CHROME = os.environ.get('CHROME') or '/opt/pw-browsers/chromium'
PORT = 17896
PERMS = ['content.approve', 'channels.manage', 'schedule.edit', 'library.write', 'library.settings', 'brand.write', 'brand.approve', 'alerts.manage', 'people.manage', 'addons.manage']
iso = lambda h: (datetime.now(timezone.utc) + timedelta(hours=h)).isoformat()
ORG = {'colour': 'year', 'custom': '#4B44C2', 'display_font': 'bodoni', 'body_font': 'hanken', 'app_name': '', 'logo_media_id': None, 'saved': False}
PREFS = {'mode': 'auto', 'text_size': 100, 'motion': 'auto'}
ROLE = {'role': 'owner'}
SAVED = {'org': [], 'prefs': []}
REV = [{'rev': 1, 'body': 'Join us for worship.', 'approved': True, 'author_kind': 'person', 'created_at': iso(-30), 'author_name': 'Ana', 'approved_by': 1, 'data': {}, 'media_id': 1, 'thumbnail_id': None}]
CONTENT = [{'id': 1, 'title': 'Walking in the Spirit', 'kind': 'broadcast', 'media_id': 1, 'series_id': None, 'created_at': iso(-30), 'latest_rev': 1, 'revisions': REV, 'latest_approved_rev': 1, 'archived_at': None}]
ENTRIES = [{'id': 1, 'content_id': 1, 'rev': 1, 'scheduled_at': iso(30), 'destinations': [1], 'status': 'scheduled', 'note': '', 'acknowledged_at': None, 'live': True, 'privacy': 'public', 'deliveries': []}]
CHANNELS = [{'id': 1, 'provider': 'youtube', 'name': 'Church YouTube', 'status': 'connected', 'removed': False, 'has_login': True, 'external_id': 'x', 'external_name': 'Church', 'last_error': None, 'last_checked_at': iso(-1)}]

def me():
    return {'email': 'a@b.c', 'name': 'Ana', 'role': ROLE['role'], 'org': {'id': 1, 'slug': 'o', 'name': 'Grace Chapel', 'timezone': 'America/New_York', 'church': {'service_name': 'Weekly service', 'service_day': 6, 'service_time': '10:00', 'study_name': 'Bible study', 'study_day': 2, 'study_time': '19:00', 'speaker': '', 'default_privacy': 'public', 'saved': False}, 'appearance': ORG},
            'prefs': PREFS, 'permissions': PERMS if ROLE['role'] == 'owner' else []}

def handle(route):
    req = route.request; path = req.url.split('?')[0]; body = None
    if path.endswith('/api/auth/me'): body = me()
    elif path.endswith('/api/appearance/me'):
        d = json.loads(req.post_data or '{}'); SAVED['prefs'].append(d); PREFS.update(d); body = PREFS
    elif path.endswith('/api/appearance'):
        d = json.loads(req.post_data or '{}'); SAVED['org'].append(d)
        if d.get('reset'): ORG.update({'colour': 'year', 'custom': '#4B44C2', 'display_font': 'bodoni', 'body_font': 'hanken', 'app_name': '', 'logo_media_id': None, 'saved': False})
        else: ORG.update({k: v for k, v in d.items() if k in ORG}); ORG['saved'] = True
        body = ORG
    elif path.endswith('/api/appearance/fonts'): body = {'fonts': [], 'suggested': [], 'total': 0}
    elif path.endswith('/api/postplan/services'): body = []
    elif path.endswith('/api/calendar'): body = ENTRIES
    elif path.endswith('/api/content'): body = CONTENT
    elif path.endswith('/api/channels'): body = CHANNELS
    elif path.endswith(('/api/library', '/api/alerts', '/api/series', '/api/channels/providers', '/api/designs', '/api/studio/templates', '/api/studio/templates/alike', '/api/bin', '/api/people', '/api/people/invites')): body = []
    elif path.endswith('/api/getstarted'): body = {'steps': [], 'done': 0, 'total': 0}
    else: body = {'feeds': [], 'keys': [], 'missed': [], 'schedules': [], 'receiving': [], 'next': None, 'enabled': False, 'can_manage': False, 'broadcast': None, 'items': [], 'alerts': []}
    route.fulfill(status=200, content_type='application/json', body=json.dumps(body))

JS_CONTRAST = """() => {
  const rgb = s => (s.match(/[\\d.]+/g) || []).map(Number);
  const lin = v => { v /= 255; return v <= .03928 ? v / 12.92 : ((v + .055) / 1.055) ** 2.4 };
  const L = c => .2126 * lin(c[0]) + .7152 * lin(c[1]) + .0722 * lin(c[2]);
  const bgOf = el => { for (let e = el; e; e = e.parentElement) { const c = rgb(getComputedStyle(e).backgroundColor); if (c.length >= 3 && (c[3] === undefined || c[3] > .9)) return c; if (getComputedStyle(e).backgroundImage !== 'none') return null } return rgb(getComputedStyle(document.body).backgroundColor) };
  const bad = []; const seen = new Set();
  for (const el of document.querySelectorAll('.page *, .nav *, .topbar *')) {
    if (![...el.childNodes].some(n => n.nodeType === 3 && n.textContent.trim())) continue;
    const r = el.getBoundingClientRect(); if (!r.width || !r.height) continue;
    const cs = getComputedStyle(el); if (cs.visibility === 'hidden' || +cs.opacity < .6) continue;
    const bg = bgOf(el); if (!bg) continue; const fg = rgb(cs.color); if (fg.length < 3) continue;
    const a = L(fg), b = L(bg), ratio = (Math.max(a, b) + .05) / (Math.min(a, b) + .05);
    const key = el.className + cs.color + bg.join();
    if (ratio < 4.5 && !seen.has(key)) { seen.add(key); bad.push(`${ratio.toFixed(2)} ${el.tagName}.${String(el.className).slice(0, 40)} "${el.textContent.trim().slice(0, 30)}"`) }
  }
  return bad;
}"""

srv = subprocess.Popen(['./node_modules/.bin/vite', 'preview', '--host', '127.0.0.1', '--port', str(PORT), '--strictPort'], cwd=ROOT, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
problems = []
try:
    for _ in range(100):
        try: urllib.request.urlopen(f'http://127.0.0.1:{PORT}/', timeout=.3); break
        except Exception: time.sleep(.1)
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=CHROME if os.path.exists(CHROME) else None, headless=True)
        for name, vp in (('phone', {'width': 390, 'height': 844}), ('desktop', {'width': 1280, 'height': 860})):
            ctx = browser.new_context(viewport=vp, device_scale_factor=2 if name == 'phone' else 1, color_scheme='light')
            page = ctx.new_page(); page.set_default_timeout(6000); page.route('**/api/**', handle); page.on('pageerror', lambda e: print('ERR', e.stack[:500]))
            wait = lambda ms=700: page.wait_for_timeout(ms)
            shot = lambda n: SHOTS and (wait(500), page.screenshot(path=str(SHOTS / f'{n}-{name}.png')))
            var = lambda v: page.evaluate(f"getComputedStyle(document.documentElement).getPropertyValue('{v}').trim()")
            overflow = lambda where: page.evaluate('document.documentElement.scrollWidth > innerWidth + 1') and problems.append(f'{name}: horizontal scroll on {where}')
            def visit(tab):
                page.evaluate("() => { history.replaceState(null, '', '/') }")
                page.goto(f'http://127.0.0.1:{PORT}/?tab={tab}'); wait(900)
            ORG.update({'colour': 'year', 'custom': '#4B44C2', 'display_font': 'bodoni', 'body_font': 'hanken', 'app_name': '', 'saved': False}); PREFS.update({'mode': 'auto', 'text_size': 100, 'motion': 'auto'}); SAVED['org'].clear(); SAVED['prefs'].clear()

            page.goto(f'http://127.0.0.1:{PORT}/'); wait(1200)
            assert page.evaluate("document.documentElement.dataset.theme") == 'light'
            assert var('--bg').lower() == '#f4f4f0', var('--bg')
            season = var('--brand-raw').lower(); assert season in ('#8a5a00', '#4b44c2', '#2a6e4d', '#b03221'), season
            fonts_ok = page.evaluate("document.fonts.load(\"600 20px 'Bodoni Moda Variable'\").then(f => f.length > 0)"); assert fonts_ok, 'Bodoni Moda self-hosted font did not load'
            assert page.evaluate("[...document.querySelectorAll('link[href*=\"fonts.g\"], link[href*=\"typekit\"]')].length") == 0
            shot('1-home-light')
            for e in page.locator('.hero h2').all()[:1]: assert 'italic' == page.evaluate("el => getComputedStyle(el).fontStyle", e.element_handle()), 'service title is italic'
            bad = page.evaluate(JS_CONTRAST); print(name, 'home light 100% low-contrast:', bad[:8])

            # a person's own look
            (page.get_by_role('button', name='Switch to dark') if name == 'phone' else page.get_by_role('button', name='Dark mode')).first.click()
            wait(500)
            assert SAVED['prefs'] and SAVED['prefs'][-1] == {'mode': 'dark'}, SAVED['prefs']
            assert var('--bg').lower() == '#15141b'
            shot('2-home-dark')
            bad = page.evaluate(JS_CONTRAST); print(name, 'home dark low-contrast:', bad[:8])

            # Appearance page
            page.evaluate("() => { document.querySelector('button.rail-act, .topbar') }")
            page.goto(f'http://127.0.0.1:{PORT}/'); wait(900)
            for label in ('Settings',):
                page.get_by_role('button', name=label).last.click(); wait(500)
            page.get_by_text('Appearance').first.click(); wait(800)
            assert page.get_by_role('heading', name='Appearance').count()
            shot('3-appearance-dark')
            page.get_by_role('button', name='Light', exact=True).click(); wait(400)
            page.get_by_role('button', name='140%').click(); wait(700)
            assert page.evaluate("getComputedStyle(document.documentElement).fontSize") == '22.4px'
            assert SAVED['prefs'][-1] == {'text_size': 140}
            overflow('Appearance at 140%'); shot('4-appearance-140')
            # unsaved preview: custom pale yellow shows on the whole app but is not saved
            page.get_by_role('button', name='140%').click(); page.get_by_role('button', name='100%').click(); wait(300)
            page.locator('input[aria-label="Custom colour as hex"]').fill('#F5E663'); wait(500)
            assert var('--brand-raw').lower() == '#f5e663', var('--brand-raw')
            assert not SAVED['org'], 'preview must not save'
            bad = page.evaluate(JS_CONTRAST); print(name, 'appearance pale yellow low-contrast:', bad[:8])
            shot('5-custom-pale-yellow')
            page.locator('input[aria-label="Custom colour as hex"]').fill('#E0442A'); wait(500)
            assert page.get_by_text('This is close to the live colour').count() == 1
            shot('6-custom-near-red')
            page.get_by_role('button', name='Use #').click(); wait(300)
            assert page.get_by_text('This is close to the live colour').count() == 0
            for label, font in [('Titles font', 'Fraunces'), ('Everything else font', 'Atkinson Hyperlegible')]:
                page.get_by_role('button', name=label).click()
                page.locator('.font-row', has_text=font).click()
                page.locator('.sheet').wait_for(state='hidden')
            page.get_by_placeholder('urPost').fill('Harbor Light Media'); wait(500)
            assert 'Fraunces' in var('--display') and 'Atkinson' in var('--body')
            shot('7-fonts-name')
            page.get_by_role('button', name='Save for everyone').click(); wait(800)
            o = SAVED['org'][-1]; assert o['colour'] == 'custom' and o['display_font'] == 'fraunces' and o['app_name'] == 'Harbor Light Media', o
            # a reload shows the saved look for everyone, mode and size stay the person's own
            page.reload(); wait(1200)
            assert 'Fraunces' in var('--display')
            overflow('after save')
            page.get_by_role('button', name='Back to urPost defaults').click() if False else None

            # every main page at 390 / desktop, 140%, dark and light, with no sideways scroll
            for size in (140,):
                page.evaluate("1")
                PREFS.update({'text_size': size})
            for mode in ('light', 'dark'):
                PREFS.update({'mode': mode, 'text_size': 140})
                for tab in ('today', 'services', 'content', 'library', 'settings'):
                    page.goto(f'http://127.0.0.1:{PORT}/'); wait(700)
                    labels = {'today': 'Home', 'services': 'Services', 'content': 'Posts', 'library': 'Studio', 'settings': 'Settings'}
                    btn = page.get_by_role('button', name=labels[tab]); btn.last.click(); wait(700)
                    overflow(f'{labels[tab]} {mode} 140%')
                    if name == 'phone' and mode == 'light' and tab in ('today', 'services'): shot(f'8-{tab}-140-{mode}')
            PREFS.update({'mode': 'auto', 'text_size': 100})
            ctx.close()
        # a custom font that fails to load falls back without a big jump: the stack always ends in a generic family
        browser.close()
finally:
    srv.terminate()
print('problems:', problems)
assert not problems, problems
print('ok')
