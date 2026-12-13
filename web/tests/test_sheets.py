"""Every help sheet and overlay uses the body font and the person's text size, and never scrolls sideways at 390px.
Run after `npm run build`:  python tests/test_sheets.py [screenshot_dir]"""
import json, os, subprocess, sys, time, urllib.request
from pathlib import Path
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
SHOTS_ARG = Path(sys.argv[1]) if len(sys.argv) > 1 else None
sys.argv = sys.argv[:1]
src = open(ROOT / 'tests' / 'test_appearance.py').read().split("JS_CONTRAST")[0]
exec(src.replace('PORT = 17896', 'PORT = 17897'))
SHOTS = SHOTS_ARG
problems = []

CHECK = """() => {
  const out = []; const sheet = document.querySelector('.sheet'); if (!sheet) return ['no sheet'];
  const body = getComputedStyle(document.body).fontFamily, root = parseFloat(getComputedStyle(document.documentElement).fontSize);
  if (sheet.scrollWidth > sheet.clientWidth + 1) out.push('sheet scrolls sideways ' + sheet.scrollWidth + '>' + sheet.clientWidth);
  if (document.documentElement.scrollWidth > innerWidth + 1) out.push('page scrolls sideways');
  for (const el of sheet.querySelectorAll('p, li, span, label, button, .help-role')) {
    if (el.closest('h2') || !el.textContent.trim()) continue;
    const cs = getComputedStyle(el);
    if (cs.fontFamily !== body) out.push('font ' + cs.fontFamily.slice(0, 24) + ' on ' + el.tagName + ' ' + el.textContent.trim().slice(0, 24));
    if (parseFloat(cs.fontSize) > root * 1.3) out.push('big text ' + cs.fontSize + ' on ' + el.textContent.trim().slice(0, 24));
  }
  return out;
}"""

srv = subprocess.Popen(['./node_modules/.bin/vite', 'preview', '--host', '127.0.0.1', '--port', '17897', '--strictPort'], cwd=ROOT, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
try:
    for _ in range(100):
        try: urllib.request.urlopen('http://127.0.0.1:17897/', timeout=.3); break
        except Exception: time.sleep(.1)
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=CHROME if os.path.exists(CHROME) else None, headless=True)
        for label, org, prefs in (('default', {}, {}), ('custom-140', {'display_font': 'montserrat', 'body_font': 'atkinson', 'colour': 'custom', 'custom': '#E0442A'}, {'text_size': 140, 'mode': 'dark'})):
            ORG.update({'colour': 'year', 'custom': '#4B44C2', 'display_font': 'bodoni', 'body_font': 'hanken', 'app_name': '', 'saved': False}); PREFS.update({'mode': 'light', 'text_size': 100, 'motion': 'auto'})
            ORG.update(org); PREFS.update(prefs)
            ctx = browser.new_context(viewport={'width': 390, 'height': 844}, device_scale_factor=2)
            page = ctx.new_page(); page.set_default_timeout(6000); page.route('**/api/**', handle); page.on('pageerror', lambda e: print('ERR', e.stack[:300]))
            page.goto('http://127.0.0.1:17897/'); page.wait_for_timeout(1000)
            seen = 0
            for tab in ('Home', 'Services', 'Posts', 'Studio', 'Settings'):
                page.get_by_role('button', name=tab).last.click(); page.wait_for_timeout(500)
                subs = [None]
                if tab == 'Settings':
                    subs = ['Church details', 'Team', 'Channels and website player', 'Appearance', 'Recently removed']
                for sub in subs:
                    if sub:
                        page.get_by_role('button', name='Settings').last.click(); page.wait_for_timeout(300)
                        page.get_by_text(sub, exact=True).first.click(); page.wait_for_timeout(600)
                    for i in range(page.locator('.help-btn:visible').count()):
                        page.locator('.help-btn:visible').nth(i).click(); page.wait_for_selector('.sheet'); page.wait_for_timeout(500)
                        bad = page.evaluate(CHECK); seen += 1
                        if bad: problems.append(f'{label} {tab}/{sub} #{i}: {bad[:4]}')
                        if SHOTS and i == 0 and tab in ('Home', 'Settings') and sub in (None, 'Appearance'): page.screenshot(path=str(SHOTS / f'help-{label}-{tab}-{sub or "page"}-phone.png'))
                        page.keyboard.press('Escape'); page.wait_for_timeout(300)
            print(label, 'help sheets checked:', seen)
            assert seen >= 8, seen
            ctx.close()
        browser.close()
finally:
    srv.terminate()
print('problems:', problems)
assert not problems, problems
print('ok')
