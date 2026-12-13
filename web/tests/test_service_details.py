"""Run after npm run build. Real local server, test channels, no publisher. Optional screenshot directory."""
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
PORT = 18599
BASE = f"http://127.0.0.1:{PORT}"
SHOTS = Path(sys.argv[1]) if len(sys.argv) > 1 else None


def run(browser, width, mode, size, change):
    page = browser.new_page(viewport={"width": width, "height": 880}, device_scale_factor=1)
    page.set_default_timeout(9000)
    errors = []
    page.on("pageerror", lambda err: errors.append(str(err)))
    request = page.request
    def btn(name):
        return page.get_by_role("button", name=name, exact=True).first

    def check(name):
        page.evaluate("document.fonts.ready")
        page.wait_for_timeout(400)
        if SHOTS and size == 100:
            page.locator(".toast").first.wait_for(state="hidden", timeout=6000)
            page.screenshot(path=str(SHOTS / f"{name}-{width}-{mode}.png"))
        problems = page.evaluate(AUDIT, ".layer" if page.locator(".sheet").count() else None)
        assert not problems, (width, mode, size, name, problems)
        assert not errors, errors

    assert request.post(BASE + "/api/auth/login", data={"email": "producer@example.org", "password": "correct horse battery"}).ok
    prefs = request.put(BASE + "/api/appearance/me", data={"mode": mode, "text_size": size})
    assert prefs.ok, (prefs.status, prefs.text()[:100])
    page.goto(BASE + "/api/health")
    page.evaluate("localStorage.setItem('tab','services');localStorage.setItem('getstarted-hidden:1','1')")
    page.goto(BASE)
    btn("Add details").wait_for()
    if change:
        btn("Add details").click()
        page.get_by_label("Title", exact=True).fill("A Faith That Listens")
        page.get_by_role("textbox", name="Description", exact=True).fill("What changes when we listen first? Join us for a study of James 1 and a conversation about making room for each other.")
        check("prepare")
        btn("Save for this date").click()
        expect(page.locator(".slot-row .slot-title").first).to_have_text("A Faith That Listens")
        page.reload()
        expect(page.locator(".slot-row .slot-title").first).to_have_text("A Faith That Listens")
        assert not any(e["title"] == "A Faith That Listens" for e in request.get(BASE + "/api/content").json())
        # Another editor saves a description and changes the title while this scheduler has the date open.
        row = page.locator(".slot-row").filter(has_text="A Faith That Listens")
        row.get_by_role("button", name="Edit details").click()
        current, = [x for s in request.get(BASE + "/api/series").json() for x in s["slots"] if x["prefill_title"] == "A Faith That Listens"]
        page.get_by_label("Title", exact=True).fill("A Faith That Listens · Part 2")
        fresh = "What changes when we listen to one another? Bring your notes on James 1."
        assert request.patch(BASE + f"/api/series/slots/{current['id']}/details", data={
            "expected_key": current["details_key"], "title": "Making time to listen", "description": fresh}).ok
        btn("Save for this date").click()
        btn("Keep my edits").wait_for()
        expect(page.locator(".sheet")).to_contain_text("Making time to listen")
        expect(btn("Save for this date")).to_be_disabled()
        check("compare")
        btn("Keep my edits").click()
        expect(page.get_by_role("textbox", name="Description", exact=True)).to_have_value(fresh)
        expect(page.get_by_label("Title", exact=True)).to_have_value("A Faith That Listens · Part 2")
        page.get_by_label("Title", exact=True).fill("A Faith That Listens")
        btn("Save for this date").click()
        page.locator(".sheet").wait_for(state="detached")
        expect(row).to_contain_text(fresh)
        # A new weekly default can match an earlier override. Just opening it must not clear it.
        series_path = BASE + f"/api/series/{current['series_id']}"
        original = current["schedule_title"]
        assert request.patch(series_path, data={"default_title": "A Faith That Listens"}).ok
        page.reload()
        btn("Edit details").click()
        expect(btn("Save for this date")).to_be_disabled()
        btn("Use schedule defaults").click()
        expect(btn("Save for this date")).to_be_enabled()
        btn("Cancel").click()
        btn("Discard changes").click()
        assert request.patch(series_path, data={"default_title": original}).ok
        page.reload()
        expect(row).to_contain_text(fresh)
    page.locator(".slot-row").filter(has_text="A Faith That Listens").first.evaluate(
        "el => el.scrollIntoView({block:'center', behavior:'instant'})")
    check("upcoming")
    if width < 560:
        assert page.locator(".calendar-entry .row-main").first.bounding_box()["width"] >= width - 80
    btn("Add details").click()
    page.get_by_label("Title", exact=True).fill("Making room for each other")
    page.get_by_role("textbox", name="Description", exact=True).fill("Join us for worship, prayer and a message about the people we make time for.")
    check("details")
    btn("Cancel").click()
    btn("Keep editing").click()
    expect(page.get_by_label("Title", exact=True)).to_have_value("Making room for each other")
    page.keyboard.press("Escape")
    btn("Discard changes").click()
    page.get_by_role("tab", name="Schedules", exact=True).click()
    btn("Add details").wait_for()
    check("schedules")
    page.get_by_role("tab", name="Upcoming", exact=True).click()
    btn("Schedule a service").click()
    btn("Plan without a video").click()
    page.get_by_label("Title", exact=True).fill("An evening of gratitude")
    page.get_by_label("Description (optional)", exact=True).fill("Bring a friend and a story of kindness to share.")
    one_day = (date.today() + timedelta(days=3)).isoformat()
    page.get_by_label("Date", exact=True).fill(one_day)
    page.locator(".sheet input[type=checkbox]").first.check()
    check("one-day")
    if change:
        btn("Save date").click()
        btn("Schedule a service").wait_for()
        page.locator(".sheet").wait_for(state="detached")
        special, = [s for s in request.get(BASE + "/api/series").json() if s["one_date"] == one_day]
        assert special["slots"][0]["description"].startswith("Bring a friend")
        assert special["slots"][0]["status"] == "open" and not special["slots"][0]["chosen"]
    else:
        page.keyboard.press("Escape")
        page.locator(".sheet").get_by_text("Plan without a video").wait_for()
        page.keyboard.press("Escape")
    page.locator(".sheet").wait_for(state="detached")
    if change:
        # Stay on this date for the upload. This must give the Producer a draft only.
        special_row = page.locator(".slot-row").filter(has_text="An evening of gratitude")
        special_row.get_by_role("button", name="Choose a video").click()
        check("choose-video")
        data = subprocess.check_output(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=c=navy:s=320x180:d=3",
                                      "-f", "lavfi", "-i", "sine=frequency=440:duration=3", "-c:v", "libx264",
                                      "-c:a", "aac", "-movflags", "frag_keyframe+empty_moov", "-f", "mp4", "pipe:1"])
        page.locator(".sheet input[type=file]").set_input_files({"name": "camera.mp4", "mimeType": "video/mp4", "buffer": data})
        special_row.get_by_role("button", name="Open service").wait_for()
        uploaded, = [c for c in request.get(BASE + "/api/content").json() if c["title"] == "An evening of gratitude"]
        assert uploaded["latest_rev"] == 1 and uploaded["latest_approved_rev"] is None
        assert uploaded["revisions"][0]["body"] == "Bring a friend and a story of kindness to share."
        assert uploaded["airs"]["slot_id"] == special["slots"][0]["id"]
        row = page.locator(".slot-row").filter(has_text="A Faith That Listens")
        row.get_by_role("button", name="Choose a video").click()
        page.locator(".sheet").get_by_text("Bible Study, Part 6", exact=True).click()
        btn("Use prepared words").wait_for()
        check("choose-words")
        btn("Use prepared words").click()
        row.get_by_role("button", name="Open service").wait_for()
        current, = [c for c in request.get(BASE + "/api/content").json() if c["title"] == "A Faith That Listens"]
        assert current["latest_rev"] == 2 and current["latest_approved_rev"] is None
        assert current["airs"]["state"] == "waiting" and current["revisions"][-1]["body"].startswith("What changes"), current
        row.get_by_role("button", name="Open service").click()
        page.get_by_role("tab", name="Words and thumbnail").click()
        expect(page.locator(".page-head")).to_contain_text("A Faith That Listens")
        assert btn("Review and approve").count() == 0
        # The original plan stays available after choosing the video. Each field can be restored on its own.
        btn("Edit the words").click()
        title = page.get_by_role("textbox", name="Title", exact=True)
        desc = page.get_by_role("textbox", name="Description", exact=True)
        title.fill("The service video title")
        desc.fill("The service video description")
        btn("Use prepared description").click()
        expect(desc).to_have_value(fresh)
        expect(title).to_have_value("The service video title")
        btn("Undo prepared description").click()
        expect(desc).to_have_value("The service video description")
        btn("Use prepared title").click()
        expect(title).to_have_value("A Faith That Listens")
        title.fill("A different manual edit")
        expect(btn("Undo prepared title")).to_have_count(0)
        check("recover-words")
        btn("Cancel").click()
        unchanged = request.get(BASE + f"/api/content/{current['id']}").json()
        assert unchanged["latest_rev"] == 2 and unchanged["title"] == current["title"]
    page.close()
    print(f"OK {width} {mode} {size}%", flush=True)


def from_home(browser):
    """When there are only open slots and posts, a producer can prepare directly from Home."""
    page = browser.new_page(viewport={"width": 390, "height": 880})
    page.set_default_timeout(10000)
    req = page.request
    assert req.post(BASE + "/api/auth/login", data={"email": "producer@example.org", "password": "correct horse battery"}).ok
    assert req.put(BASE + "/api/appearance/me", data={"mode": "light", "text_size": 100}).ok
    entries = req.get(BASE + "/api/calendar").json()
    first = next(e for e in entries if e["live"] and e["status"] == "scheduled")
    page.goto(BASE + "/api/health")
    page.evaluate("""id => {
        localStorage.setItem('tab','service')
        localStorage.setItem('service-id',String(id))
        localStorage.setItem('getstarted-hidden:1','1')
    }""", first["content_id"])
    page.goto(BASE)
    page.get_by_role("button", name="Change date or channels", exact=True).first.click()
    expect(page.locator(".sheet")).to_contain_text("Revision")
    page.keyboard.press("Escape")
    page.locator(".sheet").wait_for(state="detached")
    for entry in entries:
        if entry["status"] == "scheduled" and entry["live"]:
            assert req.patch(BASE + f"/api/calendar/{entry['id']}", data={"status": "cancelled"}).ok
    page.goto(BASE + "/api/health")
    page.evaluate("localStorage.setItem('tab','today')")
    page.goto(BASE)
    row = page.locator(".slot-row").first
    row.get_by_role("button", name="Add details").click()
    page.get_by_role("textbox", name="Title", exact=True).fill("A place at the table")
    page.get_by_role("textbox", name="Description", exact=True).fill("A message on hospitality and belonging.")
    page.get_by_role("button", name="Save for this date").click()
    expect(row).to_contain_text("A place at the table")
    expect(row.get_by_role("button", name="Choose a video")).to_be_visible()
    expect(row.get_by_role("button", name="Skip this date")).to_have_count(0)
    if SHOTS:
        page.locator(".toast").first.wait_for(state="hidden", timeout=7000)
        page.screenshot(path=str(SHOTS / "prepare-from-home-390-light.png"))
    assert not page.evaluate(AUDIT, None)
    assert not any(c["title"] == "A place at the table" for c in req.get(BASE + "/api/content").json())
    page.close()
    print("OK date controls and preparing directly from Home", flush=True)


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
                            run(browser, width, mode, size, (width, mode, size) == (390, "light", 100))
                from_home(browser)
                browser.close()
        finally:
            proc.terminate()
            proc.wait(timeout=15)


if __name__ == "__main__":
    main()
