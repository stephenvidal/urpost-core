"""An uploaded video can be used as a service: it becomes a broadcast draft that is approved and scheduled like any recording."""

import pytest

from conftest import add_person, add_recording, needs_ffmpeg, signed_in
from test_series import channel, make_series, run, slots


def used(c, media, **body):
    return c.post("/api/content/from-media", json={"media_id": media, **body})


@needs_ffmpeg
def test_an_uploaded_video_becomes_a_draft_that_needs_approval(live, short_video):
    media = add_recording(live, short_video, "Sunday message.mp4")
    r = used(live, media)
    assert r.status_code == 201, r.text
    c = r.json()
    assert c["created"] is True and c["kind"] == "broadcast" and c["title"] == "Sunday message"
    assert c["revisions"][0]["approved"] is False and c["revisions"][0]["author_kind"] == "upload"
    assert c["format_problem"] is None
    assert live.post("/api/calendar", json={"content_id": c["id"], "rev": 1, "scheduled_at": "2030-01-01T10:00:00Z",
                                            "destinations": [channel(live)]}).status_code in (409, 422)  # not approved yet
    # asking again hands back the same draft, never a second one
    again = used(live, media).json()
    assert again["id"] == c["id"] and again["created"] is False


@needs_ffmpeg
def test_it_airs_in_a_chosen_open_date_once_approved(live, short_video):
    s = make_series(live)
    third = slots(live)[2]
    media = add_recording(live, short_video, "Message")
    c = used(live, media, slot_id=third["id"]).json()
    assert c["series_id"] == s["id"]
    run(live)
    assert [x["status"] for x in slots(live)[:3]] == ["open", "open", "open"]  # not approved: nothing is scheduled
    assert live.post(f"/api/content/{c['id']}/revisions/1/approve").status_code == 200
    run(live)
    got = slots(live)
    assert [x["status"] for x in got[:3]] == ["open", "open", "filled"] and got[2]["title"] == "Message"


@needs_ffmpeg
def test_only_videos_and_taken_dates_are_refused(live, short_video):
    pic = live.post("/api/library", files={"file": ("a.png", b"\x89PNG", "image/png")}, data={"title": "a", "kind": "image"}).json()["id"]
    assert used(live, pic).status_code == 422
    assert used(live, 9999).status_code == 404
    make_series(live)
    slot = slots(live)[0]
    m = add_recording(live, short_video, "One")
    c = used(live, m, slot_id=slot["id"]).json()
    live.post(f"/api/content/{c['id']}/revisions/1/approve")
    run(live)
    other = add_recording(live, short_video, "Two")
    assert used(live, other, slot_id=slot["id"]).status_code == 409  # that date is filled now


@needs_ffmpeg
def test_a_contributor_can_make_a_draft_but_not_pick_a_service(live, live_app, short_video):
    s = make_series(live)
    media = add_recording(live, short_video, "Message")
    add_person(live, "c@x.org", "contributor")
    c = signed_in(live_app, "c@x.org")
    assert used(c, media, series_id=s["id"]).status_code == 403
    assert used(c, media).status_code == 201
