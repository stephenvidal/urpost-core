"""Run against a throwaway real server with test destinations after building web/. No network senders."""
import os
from datetime import date, timedelta
from pathlib import Path
import subprocess
import sys
import tempfile

from playwright.sync_api import sync_playwright, expect
from test_ui_audit import AUDIT, CHROME, wait_up

ROOT = Path(__file__).resolve().parents[1]
SERVER = ROOT.parent / "server"
PORT = 18598
BASE = f"http://127.0.0.1:{PORT}"
SHOTS = Path(sys.argv[1]) if len(sys.argv) > 1 else None


def ok(response):
    assert response.ok, (response.url, response.status, response.text()[:200])
    return response.json()


def load(browser, width, mode, size, destination, content_id=1):
    page = browser.new_page(viewport={"width": width, "height": 880}, device_scale_factor=1)
    page.set_default_timeout(8000)
    errors = []
    page.on("pageerror", lambda err: errors.append(str(err)))
    req = page.request
    ok(req.post(BASE + "/api/auth/login", data={"email": "owner@example.org", "password": "correct horse battery"}))
    ok(req.put(BASE + "/api/appearance/me", data={"mode": mode, "text_size": size}))
    page.goto(BASE + "/api/health")
    page.evaluate("""([tab, id]) => {
        localStorage.setItem('tab', tab)
        localStorage.setItem('service-id', String(id))
        localStorage.setItem('getstarted-hidden:1','1')
    }""", [destination, content_id])
    page.goto(BASE)

    def check(name):
        page.evaluate("document.fonts.ready")
        page.wait_for_timeout(350)
        problems = page.evaluate(AUDIT, ".layer")
        assert not problems, (width, mode, size, name, problems)
        assert not errors, errors
        if SHOTS and size == 100:
            page.locator(".toast").first.wait_for(state="hidden", timeout=6000)
            page.locator(".sheet").evaluate("s => s.scrollTop = 0")
            page.screenshot(path=str(SHOTS / f"{name}-{width}-{mode}.png"))
    return page, check


def test_review(browser, width, mode, size, exercise):
    page, check = load(browser, width, mode, size, "service")
    request = page.request
    page.get_by_role("button", name="Review and approve").first.click()
    sheet = page.locator(".sheet")
    preview = sheet.get_by_test_id("airs-preview")
    preview.wait_for()
    expect(preview.locator("video").first).to_have_attribute("src", "/api/library/1/file?inline=true#t=0")
    expect(sheet).to_contain_text("Revision 1 stays scheduled until you approve revision 2.")
    expect(sheet).to_contain_text("Church YouTube (test)")
    expect(sheet).to_contain_text("Church Facebook Page (test)")
    expect(sheet).to_contain_text("YouTube · public")
    sheet.get_by_role("button", name="Emergency hide").click()
    expect(preview.locator(".airs-label")).to_have_text("Hidden now")
    assert preview.locator("video").first.evaluate("v => v.muted")
    await_approval = sheet.get_by_role("button", name="Approve and next")
    expect(await_approval).to_be_enabled()
    await_approval.scroll_into_view_if_needed()
    check("review")
    if exercise:
        # A second editor replaces the recording while this person is looking at revision 2.
        c3 = ok(request.get(BASE + "/api/content/3"))
        old = ok(request.get(BASE + "/api/content/1"))
        reply = ok(request.put(BASE + "/api/content/1/recording", data={"media_id": c3["media_id"], "expected_rev": old["latest_rev"]}))
        assert reply["latest_rev"] == 3
        await_approval.click()
        retry = sheet.get_by_role("button", name="Review latest version")
        retry.wait_for()
        expect(await_approval).to_be_disabled()
        assert ok(request.get(BASE + "/api/content/1"))["airs"]["rev"] == 1
        retry.click()
        expect(sheet).to_contain_text("Replacement recording")
        expect(await_approval).to_be_disabled()
        check("replacement")
        sheet.get_by_role("checkbox", name="I checked the start").check()
        expect(await_approval).to_be_enabled()
        await_approval.click()
        expect(page.locator(".sheet")).not_to_contain_text("Replacement recording")
        assert ok(request.get(BASE + "/api/content/1"))["airs"]["rev"] == 3
    page.close()
    print(f"OK review {width} {mode} {size}%", flush=True)


def test_release(browser, width, mode, size, exercise):
    page, check = load(browser, width, mode, size, "service")
    page.get_by_role("tab", name="Go live").click()
    page.get_by_role("button", name="Plan B: go live by hand").first.click()
    sheet = page.locator(".sheet")
    expect(sheet).to_contain_text("additional restrictions")
    expect(sheet.locator('a[href*="/recording"]')).to_have_count(0)
    check("backup")
    page.close()

    page, check = load(browser, width, mode, size, "service", 2)
    page.get_by_role("button", name="Share", exact=True).first.click()
    sheet = page.locator(".sheet")
    select = sheet.get_by_role("combobox")
    expect(select).to_have_value("1")
    expect(sheet.get_by_role("checkbox", name="Include the current transcript")).not_to_be_checked()
    select.select_option("2")
    expect(sheet).to_contain_text("This draft is for private feedback")
    check("preview")
    if exercise:
        sheet.get_by_role("button", name="Make the link").click()
        link = sheet.locator(".share-url")
        link.wait_for()
        saved = ok(page.request.get(BASE + "/api/shares?content_id=2"))[0]
        assert saved["rev"] == 2 and saved["draft"] and not saved["include_extras"]
        assert link.input_value() == saved["url"]
        assert page.request.get(saved["url"]).ok
        ok(page.request.delete(BASE + f"/api/shares/{saved['id']}"))
        assert page.request.get(saved["url"]).status == 410
    page.close()
    print(f"OK backup and preview {width} {mode} {size}%", flush=True)


def test_wizard(browser, tmp):
    page, check = load(browser, 390, "light", 100, "services")
    req = page.request
    series = ok(req.get(BASE + "/api/series"))
    selected = next(s for s in series if s["name"] == "Tuesday Bible Study")
    slots = [x for x in selected["slots"] if x["status"] == "open"][:2]
    for i, slot in enumerate(slots, 1):
        ok(req.patch(BASE + f"/api/series/slots/{slot['id']}/details", data={
            "expected_key": slot["details_key"], "title": f"Faith in Action, Part {i}",
            "description": f"James {i} with our church family."}))
    # A special service beyond the first eight dates must still be selectable.
    for i in range(3):
        ok(req.post(BASE + "/api/series", data={
            "name": f"Later date {i}", "weekday": 1, "time": "18:00", "kind": "special",
            "one_date": (date.today() + timedelta(days=100 + i)).isoformat(),
            "default_title": f"Later service {i}", "default_description": "Join us later.",
            "destinations": selected["destinations"]}))
    # A real resumable upload, never a live connection.
    file = Path(tmp) / "camera.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc2=s=640x360:d=7:r=25",
                    "-f", "lavfi", "-i", "sine=frequency=660:duration=7", "-c:v", "libx264", "-g", "25",
                    "-c:a", "aac", "-shortest", str(file)], check=True)
    page.get_by_role("button", name="Schedule a service", exact=True).first.click()
    sheet = page.locator(".sheet")
    sheet.locator("input[type=file]").set_input_files(file)
    advance = sheet.get_by_role("button", name="Continue", exact=True)
    expect(advance).to_be_enabled(timeout=15000)
    advance.click()
    dates = sheet.locator(".wz-date")
    title, desc = sheet.get_by_label("Title", exact=True), sheet.get_by_role("textbox", name="Description", exact=True)
    assert title.bounding_box()["y"] > dates.first.bounding_box()["y"]
    sheet.get_by_role("button", name="All open dates").click()
    assert dates.count() > 9
    dates.filter(has_text="Later service 2").click()
    expect(title).to_have_value("Later service 2")
    expect(desc).to_have_value("Join us later.")
    expect(dates.filter(has_text="Later service 2")).to_have_attribute("aria-pressed", "true")
    dates.filter(has_text="Another day").click()
    expect(desc).to_have_value("")
    dates.filter(has_text="Faith in Action, Part 1").click()
    expect(title).to_have_value("Faith in Action, Part 1")
    expect(desc).to_have_value("James 1 with our church family.")
    title.fill("Faith in Action")
    dates.filter(has_text="Faith in Action, Part 2").click()
    expect(title).to_have_value("Faith in Action")
    expect(desc).to_have_value("James 2 with our church family.")
    check("wizard-words")
    advance.click()
    sheet.get_by_role("button", name="Skip for now").click()
    approve = sheet.get_by_role("button", name="Approve and schedule")
    expect(approve).to_be_enabled()
    expect(sheet).to_contain_text("James 2 with our church family.")
    check("wizard-review")
    approve.click()
    sheet.wait_for(state="detached")
    item, = [x for x in ok(req.get(BASE + "/api/content")) if x["title"] == "Faith in Action"]
    assert item["latest_rev"] == item["latest_approved_rev"] == 2
    assert item["airs"]["at"] == slots[1]["scheduled_at"] and item["airs"]["state"] == "scheduled"
    assert item["revisions"][-1]["body"] == "James 2 with our church family."
    page.close()
    print("OK upload, date switching, preparing and approving the chosen week", flush=True)


def test_refresh(browser):
    page, _ = load(browser, 390, "light", 100, "content")
    req = page.request
    item = ok(req.post(BASE + "/api/content", data={"title": "Earlier service", "body": "Beginning"}))
    path = BASE + f"/api/content/{item['id']}"
    for i in range(2, 8):
        ok(req.post(path + "/revisions", data={"body": f"Draft number {i}"}))
    page.add_init_script("""
      window.count = 0; window.ticks = []; window.offscreen = false
      Object.defineProperty(document, 'hidden', {get: () => window.offscreen})
      const oldInterval = window.setInterval.bind(window)
      window.setInterval = (fn, ms, ...other) => {
        if (ms === 20000) window.ticks.push(fn)
        return oldInterval(fn, ms, ...other)
      }
      const oldFetch = window.fetch.bind(window)
      window.fetch = async (url, options) => {
        if (String(url).startsWith('/api/content?compact=true')) {
          window.count++
          if (window.failNext) { window.failNext = false; return new Response('Offline', {status:503}) }
          const response = await oldFetch(url, options)
          if (window.hold) await new Promise(resolve => { window.release = resolve; window.hold = false })
          return response
        }
        return oldFetch(url, options)
      }
      window.visibility = hidden => { window.offscreen = hidden; document.dispatchEvent(new Event('visibilitychange')) }
    """)
    page.reload()
    page.get_by_role("button", name="Earlier service").first.wait_for()
    assert page.evaluate("window.count") == 1
    page.evaluate("visibility(true); ticks.forEach(fn => fn()); ticks.forEach(fn => fn())")
    assert page.evaluate("window.count") == 1
    page.evaluate("window.hold = true; visibility(false)")
    page.wait_for_function("!!window.release")
    ok(req.post(path + "/revisions", data={"body": "Save while refreshing", "title": "Latest service"}))
    page.evaluate("visibility(false); dispatchEvent(new Event('online')); ticks.forEach(fn => fn()); window.release()")
    latest = page.get_by_role("button", name="Latest service").first
    latest.wait_for()
    assert page.evaluate("window.count") == 3
    page.evaluate("window.failNext = true; visibility(false)")
    retry = page.get_by_role("button", name="Refresh now")
    retry.click()
    retry.wait_for(state="hidden")
    with page.expect_response(path) as full:
        latest.click()
    assert len(full.value.json()["revisions"]) == 8
    expect(page.locator(".sheet")).to_contain_text("Draft number 4")
    page.close()
    print("OK hidden tabs, overlapping refreshes, recovery and full revision history", flush=True)


def main():
    if SHOTS:
        SHOTS.mkdir(exist_ok=True, parents=True)
    with tempfile.TemporaryDirectory() as tmp:
        proc = subprocess.Popen([str(SERVER / ".venv/bin/python"), str(ROOT / "tests/seed_server.py"),
                                 str(PORT), str(Path(tmp) / "seed")], cwd=SERVER)
        try:
            wait_up(BASE + "/api/health")
            with sync_playwright() as pw:
                browser = pw.chromium.launch(executable_path=CHROME if os.path.exists(CHROME) else None, headless=True)
                for width in (390, 1280):
                    for mode in ("light", "dark"):
                        for size in (100, 140):
                            test_release(browser, width, mode, size, (width, mode, size) == (1280, "dark", 140))
                            test_review(browser, width, mode, size, (width, mode, size) == (1280, "dark", 140))
                test_wizard(browser, tmp)
                test_refresh(browser)
                browser.close()
        finally:
            proc.terminate()
            proc.wait(timeout=15)


if __name__ == "__main__":
    main()
