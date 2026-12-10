"""Replace the recording a live service airs (Dec 7, 2026): the Dec 5 Saturday feed came in with 41 skips and the
streambox's own SD-card copy was whole. The swap is the next revision (words, title, thumbnail kept), it needs an
Admin's approval, the calendar follows the approval, and the original recording is never touched."""

import subprocess
from datetime import datetime, timedelta, timezone

import pytest

from conftest import FFMPEG, add_recording, needs_ffmpeg, schedule_live
from test_series import channel


@pytest.fixture(scope="module")
def longer_video(tmp_path_factory):
    out = tmp_path_factory.mktemp("sd") / "12_05_2026_Saturday_Service_Recording.mp4"
    subprocess.run([FFMPEG, "-hide_banner", "-loglevel", "error", "-y", "-f", "lavfi", "-i", "testsrc=duration=8:size=320x240:rate=25",
                    "-f", "lavfi", "-i", "sine=frequency=330:duration=8", "-c:v", "libx264", "-g", "25", "-pix_fmt", "yuv420p",
                    "-c:a", "aac", "-shortest", str(out)], check=True)
    return out


def airing_file(c, cid):
    from urpostcore.models import ContentItem, Revision
    with c.app.state.session_factory() as db:
        item = db.get(ContentItem, cid)
        rev = db.query(Revision).filter(Revision.content_id == cid).order_by(Revision.rev.desc()).first()
        return c.app.state.broadcaster.live_media(db, item, rev).id


@needs_ffmpeg
def test_the_sd_card_copy_replaces_the_feed_after_approval_and_the_date_follows(owner, short_video, longer_video):
    entry = schedule_live(owner, short_video, [channel(owner)], title="Spiritual Weapons", hours=24 * 5)
    cid = entry["content_id"]
    original = owner.get(f"/api/content/{cid}").json()["media_id"]
    sd = add_recording(owner, longer_video, "12_05_2026_Saturday_Service_Recording.mp4")

    view = owner.get(f"/api/content/{cid}/recording").json()
    assert view["original"]["id"] == original and view["airing"] is None
    assert [x["id"] for x in view["choices"]] == [sd] and 7.5 < view["choices"][0]["duration_s"] < 8.5

    r = owner.put(f"/api/content/{cid}/recording", json={"media_id": sd})
    assert r.status_code == 200, r.text
    got = r.json()
    assert got["changed"] is True and got["format_problem"] is None and got["latest_rev"] == 2
    last = got["revisions"][-1]
    assert last["approved"] is False and last["media_id"] == sd and got["title"] == "Spiritual Weapons"
    assert got["revisions"][-1]["body"] == got["revisions"][0]["body"]  # the words stay
    assert got["media_id"] == original  # the service's original recording never changes
    # until an Admin approves, the approved revision (the feed) is what airs
    cal = [e for e in owner.get("/api/calendar").json() if e["content_id"] == cid and e["status"] != "cancelled"]
    assert len(cal) == 1 and cal[0]["rev"] == 1
    assert owner.put(f"/api/content/{cid}/recording", json={"media_id": sd}).json()["changed"] is False  # a double tap

    assert owner.post(f"/api/content/{cid}/revisions/2/approve").status_code == 200
    cal = [e for e in owner.get("/api/calendar").json() if e["content_id"] == cid and e["status"] != "cancelled"]
    assert len(cal) == 1 and cal[0]["rev"] == 2  # the same date, now with the whole recording
    assert airing_file(owner, cid) == sd
    assert owner.get(f"/api/content/{cid}/recording").json()["airing"]["id"] == sd

    back = owner.put(f"/api/content/{cid}/recording", json={"media_id": original}).json()  # and back again
    assert back["latest_rev"] == 3 and back["revisions"][-1]["media_id"] is None


@needs_ffmpeg
def test_only_a_video_and_only_by_people_who_write(owner, short_video, tmp_path):
    from conftest import add_person, signed_in
    entry = schedule_live(owner, short_video, [channel(owner)], hours=24 * 5)
    cid = entry["content_id"]
    sound = tmp_path / "talk.m4a"
    subprocess.run([FFMPEG, "-v", "error", "-y", "-f", "lavfi", "-i", "sine=duration=2", "-c:a", "aac", str(sound)], check=True)
    with open(sound, "rb") as f:
        sid = owner.post("/api/library", files={"file": ("talk.m4a", f, "audio/mp4")}, data={"title": "Talk", "kind": "recording"}).json()["id"]
    r = owner.put(f"/api/content/{cid}/recording", json={"media_id": sid})
    assert r.status_code == 422 and "video" in r.json()["detail"]
    assert owner.put(f"/api/content/{cid}/recording", json={"media_id": 9999}).status_code == 404
    add_person(owner, "viewer@example.com", "viewer")
    viewer = signed_in(owner.app, "viewer@example.com")
    assert viewer.get(f"/api/content/{cid}/recording").status_code == 403
    assert viewer.put(f"/api/content/{cid}/recording", json={"media_id": sid}).status_code == 403
    post = owner.post("/api/content", json={"kind": "post", "title": "P", "body": "x"}).json()
    assert owner.get(f"/api/content/{post['id']}/recording").status_code == 409


@needs_ffmpeg
def test_a_feed_with_gaps_is_named_with_how_much_is_missing(owner, short_video):
    """Feeds filed before gaps were measured get an estimate: how long the push lasted, less the recording's length."""
    from urpostcore.models import StreamboxFeed
    entry = schedule_live(owner, short_video, [channel(owner)], hours=24 * 5)
    cid = entry["content_id"]
    media = owner.get(f"/api/content/{cid}").json()["media_id"]
    start = datetime(2026, 12, 5, 16, 16, 30, tzinfo=timezone.utc)
    with owner.app.state.session_factory() as db:
        db.add(StreamboxFeed(org_id=1, key_id=1, status="done", started_at=start, ended_at=start + timedelta(seconds=4267),
                             media_id=media, content_id=cid, detail={"duration_s": 3616.5}))
        db.commit()
    feed = owner.get(f"/api/content/{cid}/recording").json()["feed"]
    assert feed["drops"] is None and 580 <= feed["missing_s"] <= 600  # Dec 5: 71 min of push, 60 min of recording


@needs_ffmpeg
def test_the_feed_counts_as_aired_when_its_replacement_aired(owner, short_video, longer_video):
    """The NAS rules: a service aired from its replacement has aired, so the feed it replaced may leave too."""
    from test_offload import aired
    from urpostcore import offload
    from urpostcore.scope import Scope
    sd = add_recording(owner, longer_video, "SD")
    feed = add_recording(owner, short_video, "Feed")
    item = owner.post("/api/content", json={"kind": "broadcast", "title": "Svc", "body": "x", "media_id": feed}).json()
    assert owner.put(f"/api/content/{item['id']}/recording", json={"media_id": sd}).status_code == 200
    aired(owner, sd, days_ago=8)
    with owner.app.state.session_factory() as db:
        assert offload.aired_at(Scope(db, 1), feed) is not None


@needs_ffmpeg
def test_a_replaced_recording_is_not_called_the_cinematic_version(owner, short_video, longer_video):
    """Dec 10, 2026: the service sheet said "The service airs this video" under Cinematic version for a service whose
    feed was replaced by the SD-card copy. Only a real cinematic version counts as one."""
    entry = schedule_live(owner, short_video, [channel(owner)], title="Spiritual Weapons", hours=24 * 5)
    cid = entry["content_id"]
    sd = add_recording(owner, longer_video, "12_05_2026_Saturday_Service_Recording.mp4")
    assert owner.put(f"/api/content/{cid}/recording", json={"media_id": sd}).status_code == 200
    st = owner.get(f"/api/content/{cid}/cinematic").json()
    assert st["possible"] and st["using"] is None and st["versions"] == []
