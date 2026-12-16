"""Browser contract test using synthetic intercepted APIs; never connects to a real service."""
import os, subprocess, time, urllib.request
from pathlib import Path
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
CHROME = os.environ.get('CHROME') or os.path.expanduser('~/.cache/ms-playwright/chromium-1248/chrome-linux64/chrome')
p = subprocess.Popen(['./node_modules/.bin/vite', '--host', '127.0.0.1', '--port', '17894', '--strictPort'], cwd=ROOT, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

def route_api(route):
    if '/creative/items/12/proof' in route.request.url:
        route.fulfill(json=dict(rev=5, method='AI selection', lines=[], references=[], video_id=7, start=4, end=11))
    else:
        route.abort()

try:
    for _ in range(100):
        try: urllib.request.urlopen('http://127.0.0.1:17894/tests/refresh.html', timeout=.3); break
        except Exception: time.sleep(.1)
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=CHROME if os.path.exists(CHROME) else None, headless=True)
        page = browser.new_page(viewport={'width': 390, 'height': 844})
        page.route('**/api/**', route_api)
        for width in (390, 1280):
            page.set_viewport_size({'width': width, 'height': 844})
            fixture = 'http://127.0.0.1:17894/tests/refresh.html'
            for mode in ('?edit', ''):
                page.goto(fixture + mode)
                if mode:
                    words = page.get_by_label('Words')
                    words.fill('Keep typing')
                    words.press('ArrowLeft')
                else:
                    page.locator('summary').first.click()
                for tick in range(1, 7):
                    # Refresh the parent without moving the pointer or focus.
                    page.evaluate("document.querySelector('#poll').click()")
                    page.wait_for_function("n => document.querySelector('#poll').textContent === 'Refresh ' + n", arg=tick)
                if mode:
                    page.keyboard.type('!')
                    assert words.input_value() == 'Keep typin!g'
                else:
                    assert page.locator('summary').count() == 1 and page.locator('details[open]').count() == 1
                page.keyboard.press('Escape')
                assert page.locator('output').inner_text() == '6'
        browser.close()
    print('PASS: compare count, open state, caret and Escape at both widths')
finally:
    p.terminate()
    p.wait(timeout=10)
