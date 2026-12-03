"""Stephen's Nov 28 journey and its neighbours: an uploaded (or streambox) service goes on the calendar exactly once,
always with the newest revision a person approved, and its title is part of what is approved."""

import base64
import threading

from conftest import add_recording, needs_ffmpeg
from test_series import channel, make_series, run, slots

PNG = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==")


def picture(c):
    return c.post("/api/library", files={"file": ("t.png", PNG, "image/png")}, data={"title": "Thumb", "kind": "image"}).json()["id"]


def entries(c, cid):
    return [e for e in c.get("/api/calendar").json() if e["content_id"] == cid and e["status"] != "cancelled"]


def approve(c, cid, rev):
    r = c.post(f"/api/content/{cid}/revisions/{rev}/approve")
    assert r.status_code == 200, r.text
    return r.json()


def edit(c, cid, **body):
    r = c.post(f"/api/content/{cid}/revisions", json=body)
    assert r.status_code == 201, r.text
    return r.json()


def by_hand(c, cid, rev, at, dest):
    return c.post("/api/calendar", json={"content_id": cid, "rev": rev, "scheduled_at": at, "destinations": dest})


def bc_of(c, entry_id):
    from urpostcore.models import Broadcast, Revision
    with c.app.state.session_factory() as db:
        b = db.query(Broadcast).filter(Broadcast.entry_id == entry_id).one()
        return b.status, db.get(Revision, b.revision_id).rev


def upload_for_slot(c, video, slot_id, name="Walking in the Spirit.mp4"):
    media = add_recording(c, video, name)
    r = c.post("/api/content/from-media", json={"media_id": media, "slot_id": slot_id})
    assert r.status_code == 201, r.text
    return r.json()


@needs_ffmpeg
def test_stephens_journey_schedules_the_service_once_with_everything_he_approved(live, short_video):
    s = make_series(live)
    slot = slots(live)[0]
    c = upload_for_slot(live, short_video, slot["id"])
    cid = c["id"]
    assert c["airs"]["state"] == "waiting" and c["airs"]["slot_id"] == slot["id"]  # the app can say which date before approval
    pic = picture(live)
    assert live.put(f"/api/content/{cid}/covers", json={"expected_rev": 1, "upcoming_mode": "custom", "upcoming_thumbnail_id": pic}).status_code == 200
    approve(live, cid, 2)  # the service: it takes the chosen date at once
    [e] = entries(live, cid)
    assert e["scheduled_at"] == slot["scheduled_at"] and e["rev"] == 2
    got = edit(live, cid, title="Walking in the Spirit, Part 2", body="Join us live this Wednesday.")
    assert got["title"] == "Walking in the Spirit, Part 2" and got["latest_rev"] == 3
    assert entries(live, cid)[0]["rev"] == 2  # until it is approved, the approved version stays what airs
    # picking a day and time again: refused, and told where it already is
    r = by_hand(live, cid, 2, "2030-01-01T10:00:00Z", s["destinations"])
    assert r.status_code == 409 and "already scheduled" in r.json()["detail"]
    detail = approve(live, cid, 3)  # approving the words: the scheduled service now uses them
    [e] = entries(live, cid)
    assert e["rev"] == 3 and detail["airs"]["state"] == "scheduled" and detail["airs"]["rev"] == 3
    assert bc_of(live, e["id"]) == ("scheduled", 3)
    run(live)
    assert len(entries(live, cid)) == 1 and slots(live)[0]["status"] == "filled"
    # what goes out: the approved title, description and thumbnail of revision 3
    from urpostcore.models import Broadcast
    with live.app.state.session_factory() as db:
        b = db.query(Broadcast).filter(Broadcast.entry_id == e["id"]).one()
        ctx = live.app.state.broadcaster._ctx(db, b)
    assert ctx.title == "Walking in the Spirit, Part 2" and ctx.description == "Join us live this Wednesday."
    assert ctx.thumbnail_path is not None


@needs_ffmpeg
def test_approve_first_then_schedule_by_hand_is_one_entry_in_every_order(live, short_video):
    """The other orders Stephen could take: schedule by hand before tagging, tag afterwards, approve twice."""
    s = make_series(live)
    media = add_recording(live, short_video, "Message.mp4")
    c = live.post("/api/content/from-media", json={"media_id": media}).json()  # no date chosen
    assert c["airs"] == {"state": "none"}
    approve(live, c["id"], 1)
    approve(live, c["id"], 1)  # a second tap changes nothing
    first = slots(live)[1]
    assert by_hand(live, c["id"], 1, first["scheduled_at"], s["destinations"]).status_code == 201
    assert live.put(f"/api/content/{c['id']}/series", json={"series_id": s["id"]}).status_code == 200  # tagged afterwards
    run(live)
    assert len(entries(live, c["id"])) == 1
    assert [x["status"] for x in slots(live)[:2]] == ["open", "filled"]  # by hand at a week's time fills that week


@needs_ffmpeg
def test_a_streambox_style_tagged_recording_is_never_doubled_by_the_schedule_sheet(live, short_video):
    s = make_series(live)
    media = add_recording(live, short_video, "Feed")
    cid = live.post("/api/content", json={"kind": "broadcast", "title": "Feed", "body": "", "media_id": media, "series_id": s["id"]}).json()["id"]
    approve(live, cid, 1)
    [e] = entries(live, cid)
    assert by_hand(live, cid, 1, e["scheduled_at"], s["destinations"]).status_code == 409
    # cancelled: it may be scheduled again, once
    assert live.patch(f"/api/calendar/{e['id']}", json={"status": "cancelled"}).status_code == 200
    assert by_hand(live, cid, 1, "2030-01-01T10:00:00Z", s["destinations"]).status_code == 201
    assert by_hand(live, cid, 1, "2030-01-08T10:00:00Z", s["destinations"]).status_code == 409


@needs_ffmpeg
def test_double_taps_make_one_draft_and_one_entry(live, short_video):
    s = make_series(live)
    media = add_recording(live, short_video, "Tap.mp4")
    out = []
    go = lambda: out.append(live.post("/api/content/from-media", json={"media_id": media}).json()["id"])  # noqa: E731
    ts = [threading.Thread(target=go) for _ in range(3)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert len(set(out)) == 1
    cid = out[0]
    approve(live, cid, 1)
    codes = []
    go = lambda: codes.append(by_hand(live, cid, 1, "2030-01-01T10:00:00Z", s["destinations"]).status_code)  # noqa: E731
    ts = [threading.Thread(target=go) for _ in range(3)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert sorted(codes) == [201, 409, 409] and len(entries(live, cid)) == 1


@needs_ffmpeg
def test_a_started_or_held_service_keeps_its_revision_until_a_person_moves_it(live, short_video):
    s = make_series(live)
    media = add_recording(live, short_video, "Held.mp4")
    cid = live.post("/api/content/from-media", json={"media_id": media}).json()["id"]
    approve(live, cid, 1)
    e = by_hand(live, cid, 1, "2030-01-01T10:00:00Z", s["destinations"]).json()
    from urpostcore.models import Broadcast, CalendarEntry
    with live.app.state.session_factory() as db:
        db.query(CalendarEntry).filter(CalendarEntry.id == e["id"]).update({"status": "held"})
        db.query(Broadcast).filter(Broadcast.entry_id == e["id"]).update({"status": "canceled"})
        db.commit()
    edit(live, cid, body="Newer words")
    approve(live, cid, 2)
    [got] = entries(live, cid)
    assert got["status"] == "held" and got["rev"] == 2  # the new words wait with it; it stays held for a person
    assert bc_of(live, e["id"])[0] == "canceled"
    with live.app.state.session_factory() as db:
        db.query(CalendarEntry).filter(CalendarEntry.id == e["id"]).update({"status": "publishing"})
        db.query(Broadcast).filter(Broadcast.entry_id == e["id"]).update({"status": "live"})
        db.commit()
    edit(live, cid, body="Even newer")
    approve(live, cid, 3)
    assert entries(live, cid)[0]["rev"] == 2  # on air: what went out stays what went out


def test_titles_are_part_of_a_revision(owner):
    cid = owner.post("/api/content", json={"kind": "post", "title": "Hello", "body": "Words"}).json()["id"]
    approve(owner, cid, 1)
    same = owner.post(f"/api/content/{cid}/revisions", json={"body": "Words", "title": "Hello"}).json()
    assert same["latest_rev"] == 1  # nothing changed, nothing to approve again
    assert owner.post(f"/api/content/{cid}/revisions", json={"body": "Words", "title": "  "}).status_code == 422
    got = edit(owner, cid, body="Words", title="Hello again")
    assert got["title"] == "Hello again" and got["revisions"][0]["title"] == "Hello" and got["revisions"][1]["approved"] is False
    kept = edit(owner, cid, body="Other words")  # the title is kept when only the words change
    assert kept["revisions"][-1]["title"] == "Hello again"


def test_a_post_may_go_out_twice_but_not_twice_at_once(owner):
    ch = channel(owner)
    cid = owner.post("/api/content", json={"kind": "post", "title": "P", "body": "Words"}).json()["id"]
    approve(owner, cid, 1)
    assert by_hand(owner, cid, 1, "2030-01-01T10:00:00Z", [ch]).status_code == 201
    assert by_hand(owner, cid, 1, "2030-01-01T10:02:00Z", [ch]).status_code == 409
    assert by_hand(owner, cid, 1, "2030-01-03T10:00:00Z", [ch]).status_code == 201
    other = channel(owner, "Other")
    assert by_hand(owner, cid, 1, "2030-01-01T10:00:00Z", [other]).status_code == 201
    edit(owner, cid, body="Fixed a typo")
    approve(owner, cid, 2)
    assert {e["rev"] for e in entries(owner, cid)} == {2}  # every waiting send now uses the approved fix


@needs_ffmpeg
def test_an_open_date_can_be_given_a_service_and_keeps_it(live, short_video):
    """Services › Upcoming › an open date › Choose a video: approved goes on now, unapproved keeps the date."""
    s = make_series(live)
    first, second = slots(live)[0], slots(live)[1]
    older = live.post("/api/content/from-media", json={"media_id": add_recording(live, short_video, "Older.mp4")}).json()["id"]
    live.put(f"/api/content/{older}/series", json={"series_id": s["id"]})
    chosen = live.post("/api/content/from-media", json={"media_id": add_recording(live, short_video, "Chosen.mp4")}).json()["id"]
    r = live.post(f"/api/series/slots/{first['id']}/use", json={"content_id": chosen})
    assert r.status_code == 200 and r.json()["chosen"]["content_id"] == chosen
    assert live.get(f"/api/content/{chosen}").json()["airs"]["slot_id"] == first["id"]
    approve(live, older, 1)  # the older tagged one doesn't take the date kept for the chosen one
    got = slots(live)
    assert got[0]["status"] == "open" and got[1]["status"] == "filled" and got[1]["title"] == "Older"
    approve(live, chosen, 1)
    got = slots(live)
    assert got[0]["status"] == "filled" and got[0]["title"] == "Chosen" and len(entries(live, chosen)) == 1
    # an already scheduled service can't be given a second date
    assert live.post(f"/api/series/slots/{got[2]['id']}/use", json={"content_id": chosen}).status_code == 409
    assert live.post(f"/api/series/slots/{first['id']}/use", json={"content_id": older}).status_code == 409  # filled


@needs_ffmpeg
def test_an_approved_service_given_a_date_goes_on_at_once_and_a_new_choice_replaces_the_old(live, short_video):
    s = make_series(live)
    slot = slots(live)[0]
    a = live.post("/api/content/from-media", json={"media_id": add_recording(live, short_video, "A.mp4")}).json()["id"]
    b = live.post("/api/content/from-media", json={"media_id": add_recording(live, short_video, "B.mp4")}).json()["id"]
    live.post(f"/api/series/slots/{slot['id']}/use", json={"content_id": a})
    live.post(f"/api/series/slots/{slot['id']}/use", json={"content_id": b})  # changed their mind
    assert slots(live)[0]["chosen"]["content_id"] == b
    approve(live, b, 1)
    [e] = entries(live, b)
    assert e["scheduled_at"] == slot["scheduled_at"] and e["destinations"] == s["destinations"]


@needs_ffmpeg
def test_a_service_that_aired_says_so_and_never_names_a_later_date(live, short_video):
    """Dec 3 review: Part 6 aired, yet its sheet said it was waiting for the next open Bible Study date."""
    make_series(live)
    slot = slots(live)[0]
    cid = upload_for_slot(live, short_video, slot["id"])["id"]
    approve(live, cid, 1)
    [e] = entries(live, cid)
    from urpostcore.models import CalendarEntry
    with live.app.state.session_factory() as db:  # it went out
        db.get(CalendarEntry, e["id"]).status = "published"
        db.commit()
    run(live)
    airs = live.get(f"/api/content/{cid}").json()["airs"]
    assert airs["state"] == "aired" and airs["status"] == "published" and airs["entry_id"] == e["id"] and airs["rev"] == 1
    assert len(entries(live, cid)) == 1  # and the schedule never gave it another week
