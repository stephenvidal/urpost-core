"""Google font picker, in a real browser against the built app (API faked; the font file is served from the fake core).
Run after `npm run build`:  python tests/test_fonts.py [screenshot_dir]"""
import json, os, subprocess, sys, time, urllib.request
from pathlib import Path
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
SHOTS_ARG = Path(sys.argv[1]) if len(sys.argv) > 1 else None
sys.argv = sys.argv[:1]
exec(open(ROOT / 'tests' / 'test_appearance.py').read().split("JS_CONTRAST")[0].replace('PORT = 17896', 'PORT = 17898'))
SHOTS = SHOTS_ARG
WOFF = (ROOT / 'node_modules/@fontsource/young-serif/files/young-serif-latin-400-normal.woff2').read_bytes()
FONTS = [{'id': i, 'family': f, 'category': c} for i, f, c in (('playfair-display', 'Playfair Display', 'serif'), ('lora', 'Lora', 'serif'), ('inter', 'Inter', 'sans-serif'), ('lobster', 'Lobster', 'display'), ('pacifico', 'Pacifico', 'handwriting'), ('roboto', 'Roboto', 'sans-serif'))]
requests_seen = []
base_handle = handle

def handle2(route):
    req = route.request; path = req.url.split('?')[0]
    if path.endswith('/api/appearance/fonts'):
        q = (req.url.split('q=')[1].split('&')[0] if 'q=' in req.url else '').lower()
        rows = [f for f in FONTS if q in f['family'].lower()]
        return route.fulfill(status=200, content_type='application/json', body=json.dumps({'total': len(rows), 'fonts': rows, 'suggested': FONTS[:3]}))
    if '/api/appearance/fonts/' in path and req.method == 'POST':
        fid = path.rsplit('/', 1)[1]; fam = next(f['family'] for f in FONTS if f['id'] == fid)
        return route.fulfill(status=200, content_type='application/json', body=json.dumps({'family': fam, 'category': 'serif', 'title_weight': 400, 'title_italic': False, 'files': [{'weight': 400, 'style': 'normal', 'url': f'/api/public/fonts/o/{fid}/400-normal.woff2'}]}))
    if '/api/public/fonts/' in path:
        return route.fulfill(status=200, content_type='font/woff2', body=WOFF)
    base_handle(route)

srv = subprocess.Popen(['./node_modules/.bin/vite', 'preview', '--host', '127.0.0.1', '--port', '17898', '--strictPort'], cwd=ROOT, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
try:
    for _ in range(100):
        try: urllib.request.urlopen('http://127.0.0.1:17898/', timeout=.3); break
        except Exception: time.sleep(.1)
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=CHROME if os.path.exists(CHROME) else None, headless=True)
        for name, vp in (('phone', {'width': 390, 'height': 844}), ('desktop', {'width': 1280, 'height': 860})):
            ORG.update({'colour': 'year', 'display_font': 'bodoni', 'body_font': 'hanken', 'saved': False}); PREFS.update({'mode': 'light', 'text_size': 100}); SAVED['org'].clear()
            ctx = browser.new_context(viewport=vp, device_scale_factor=2 if name == 'phone' else 1)
            page = ctx.new_page(); page.set_default_timeout(6000); page.route('**/api/**', handle2); page.on('pageerror', lambda e: print('ERR', e.stack[:300]))
            page.on('request', lambda r: requests_seen.append(r.url))
            wait = lambda ms=600: page.wait_for_timeout(ms)
            page.goto('http://127.0.0.1:17898/'); wait(1000)
            page.get_by_role('button', name='Settings').last.click(); wait(400)
            page.get_by_text('Appearance').first.click(); wait(700)
            page.get_by_role('button', name='Titles font: Bodoni Moda. Change').click(); page.wait_for_selector('.sheet'); wait(500)
            assert page.get_by_text('Bundled with urPost').count() and page.get_by_text('Suggested').count()
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1"), 'sideways scroll in the picker'
            if SHOTS: page.screenshot(path=str(SHOTS / f'font-picker-{name}.png'))
            page.get_by_placeholder('Search all Google Fonts').fill('lora'); wait(900)
            assert page.get_by_text('1 found').count() == 1
            page.locator('.font-row', has_text='Lora').click(); wait(900)
            assert page.locator('.sheet').count() == 0
            assert page.evaluate("getComputedStyle(document.documentElement).getPropertyValue('--display')").startswith("'Lora'")
            assert page.evaluate("document.fonts.load(\"400 20px 'Lora'\").then(f => f.length > 0)"), 'font file from core did not load'
            assert not SAVED['org'], 'picking is a preview, not a save'
            if SHOTS: page.screenshot(path=str(SHOTS / f'font-chosen-preview-{name}.png'))
            page.get_by_role('button', name='Everything else font: Hanken Grotesk. Change').click(); page.wait_for_selector('.sheet'); wait(400)
            page.locator('.font-row', has_text='Roboto').first.click(); wait(900)
            page.get_by_role('button', name='Save for everyone').click(); wait(800)
            o = SAVED['org'][-1]; assert o['display_font'] == 'g:lora' and o['body_font'] == 'g:roboto', o
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1")
            ctx.close()
        browser.close()
finally:
    srv.terminate()
outside = sorted({u.split('/')[2] for u in requests_seen if not u.startswith('data:') and u.split('/')[2] != '127.0.0.1:17898'})
print('hosts contacted other than the app:', outside)
assert not outside, outside
print('ok')
