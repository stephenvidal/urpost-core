"""The website player: public, read-only, only public broadcasts, and a snippet people can paste."""

from datetime import datetime, timedelta, timezone

from sqlalchemy import select

from conftest import needs_ffmpeg, schedule_live
from urpostcore.models import Broadcast, BroadcastDestination


def test_it_is_off_until_switched_on_and_the_snippet_names_the_embed(owner):
    assert owner.get("/api/player").json()["enabled"] is False
    off = owner.get("/embed/rore")
    assert off.status_code == 404 and off.headers["content-type"].startswith("text/html") and "Nothing is on air" in off.text
    assert owner.get("/api/public/live/rore").status_code == 404
    got = owner.put("/api/player", json={"enabled": True}).json()
    assert got["slug"] == "rore" and "/embed/rore" in got["snippet"] and got["snippet"].startswith("<iframe ")
    page = owner.get("/embed/rore")
    assert page.status_code == 200 and "frame-ancestors *" in page.headers["content-security-policy"]
    assert 'TZ="UTC"' in page.text and "timeZoneName" in page.text  # times are the church's, with the zone named
    assert owner.get("/watch/rore").status_code == 200
    assert owner.put("/api/player", json={"enabled": False}).json()["enabled"] is False
    assert owner.get("/embed/rore").status_code == 404


def test_the_name_is_checked_and_unique(app, owner):
    assert owner.put("/api/player", json={"enabled": True, "slug": "No Way!"}).status_code == 422
    assert owner.put("/api/player", json={"enabled": True, "slug": "sunday-live"}).json()["slug"] == "sunday-live"
    from urpostcore.models import Organization
    with app.state.session_factory() as db:  # a second organization already using the name
        db.add(Organization(slug="other", name="Other", player_slug="taken-name"))
        db.commit()
    assert owner.put("/api/player", json={"enabled": True, "slug": "taken-name"}).status_code == 409


def test_nothing_scheduled_is_offline_and_anyone_can_read_it(owner):
    owner.put("/api/player", json={"enabled": True})
    from fastapi.testclient import TestClient
    anon = TestClient(owner.app)
    r = anon.get("/api/public/live/rore")
    assert r.status_code == 200 and r.json()["state"] == "offline" and r.headers["access-control-allow-origin"] == "*"


@needs_ffmpeg
def test_upcoming_then_live_only_for_public_broadcasts(live, short_video):
    from fastapi.testclient import TestClient
    live.put("/api/player", json={"enabled": True})
    ch = live.post("/api/channels", json={"provider": "test", "name": "T"}).json()["id"]
    private = schedule_live(live, short_video, [ch], title="Hidden", privacy="unlisted", hours=1)
    anon = TestClient(live.app)
    assert anon.get("/api/public/live/rore").json()["state"] == "offline"  # unlisted broadcasts are never shown
    entry = schedule_live(live, short_video, [ch], title="Sunday Service", hours=3)
    got = anon.get("/api/public/live/rore").json()
    assert got["state"] == "upcoming" and got["next"]["title"] == "Sunday Service" and got["live"] is None
    with live.app.state.session_factory() as db:
        b = db.get(Broadcast, entry["bid"])
        b.status = "live"
        db.add(BroadcastDestination(org_id=b.org_id, broadcast_id=b.id, channel_id=ch, status="live",
                                    external_id="abc123DEF45", watch_url="https://www.youtube.com/watch?v=abc123DEF45"))
        db.commit()
    got = anon.get("/api/public/live/rore").json()
    assert got["state"] == "live" and got["live"]["title"] == "Sunday Service"
    assert "Hidden" not in str(got) and private["bid"] != entry["bid"]
