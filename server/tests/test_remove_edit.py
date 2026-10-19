"""Anything that can be added can be edited or removed, without losing history or breaking what's on air."""

from fastapi.testclient import TestClient

from conftest import PASSWORD, add_person, needs_ffmpeg, schedule_live, signed_in
from urpostcore.broadcast.providers import Provider
from urpostcore.models import Broadcast, BroadcastDestination, CalendarEntry, Channel

WHEN = "2026-10-25T19:30:00-04:00"


def channel(c, name="Test"):
    r = c.post("/api/channels", json={"provider": "test", "name": name, "token": "first"})
    assert r.status_code == 201, r.text
    return r.json()["id"]


def scheduled(c, dest, title="Sunday"):
    item = c.post("/api/content", json={"title": title, "body": "b"}).json()
    c.post(f"/api/content/{item['id']}/revisions/1/approve")
    r = c.post("/api/calendar", json={"content_id": item["id"], "rev": 1, "scheduled_at": WHEN, "destinations": dest})
    assert r.status_code == 201, r.text
    return r.json()


def entry(c, eid):
    return next(e for e in c.get("/api/calendar").json() if e["id"] == eid)


# ---- channels ------------------------------------------------------------------------------------

def test_a_channel_can_be_renamed_and_given_a_new_login_that_is_checked_again(owner):
    cid = channel(owner)
    assert owner.post(f"/api/channels/{cid}/check").json()["status"] == "connected"
    r = owner.patch(f"/api/channels/{cid}", json={"name": "Church Page"}).json()
    assert r["name"] == "Church Page" and r["status"] == "connected"  # a rename keeps the login as it was
    r = owner.patch(f"/api/channels/{cid}", json={"token": "second"}).json()
    assert r["status"] == "unchecked" and r["has_login"]  # nothing goes out until the new login is checked
    assert "second" not in str(r)


def test_removing_a_channel_takes_it_off_whats_scheduled_and_keeps_receipts(owner):
    a, b = channel(owner, "A"), channel(owner, "B")
    both, only_a, only_b = scheduled(owner, [a, b]), scheduled(owner, [a]), scheduled(owner, [b])
    use = owner.get(f"/api/channels/{a}/usage").json()
    assert use["busy"] is None
    assert {(u["id"], u["only_channel"]) for u in use["upcoming"]} == {(both["id"], False), (only_a["id"], True)}
    r = owner.delete(f"/api/channels/{a}")
    assert r.json() == {"ok": True, "entries_changed": 1, "entries_cancelled": 1}
    assert entry(owner, both["id"])["destinations"] == [b] and entry(owner, both["id"])["status"] == "scheduled"
    gone = entry(owner, only_a["id"])
    assert gone["status"] == "cancelled" and "only channel" in gone["note"]
    assert entry(owner, only_b["id"])["destinations"] == [b]
    # The row stays so old receipts keep its name, but its login is erased and nothing can use it again.
    row = next(c for c in owner.get("/api/channels").json() if c["id"] == a)
    assert row["removed"] and not row["has_login"]
    with owner.app.state.session_factory() as db:
        assert db.get(Channel, a).sealed == ""
    assert owner.post(f"/api/channels/{a}/check").status_code == 404
    assert owner.patch(f"/api/channels/{a}", json={"name": "x"}).status_code == 404
    assert owner.delete(f"/api/channels/{a}").status_code == 404
    assert owner.post("/api/calendar", json={"content_id": only_b["content_id"], "rev": 1, "scheduled_at": WHEN,
                                             "destinations": [a]}).status_code == 422


def test_a_channel_being_sent_to_cannot_be_removed(owner):
    a = channel(owner)
    e = scheduled(owner, [a])
    with owner.app.state.session_factory() as db:
        db.get(CalendarEntry, e["id"]).status = "publishing"
        db.commit()
    r = owner.delete(f"/api/channels/{a}")
    assert r.status_code == 409 and "right now" in r.json()["detail"]


def test_only_owners_and_admins_remove_channels(app, owner):
    a = channel(owner)
    add_person(owner, "p@example.org", "producer")
    producer = signed_in(app, "p@example.org")
    assert producer.delete(f"/api/channels/{a}").status_code == 403
    assert producer.patch(f"/api/channels/{a}", json={"name": "x"}).status_code == 403


@needs_ffmpeg
def test_removing_a_channel_takes_down_its_primed_live_event_and_keeps_the_others(live, short_video):
    class Tracks(Provider):
        key, label, primes_early = "test", "Test channel", True

        def __init__(self):
            self.cancelled = 0

        def prime(self, ch, secrets, ctx):
            return {"external_id": f"ev-{ch.id}", "watch_url": None, "secret": {"stream_url": "x"}}

        def cancel(self, ch, secrets, state):
            assert secrets  # taken down while the login still works
            self.cancelled += 1

    prov = Tracks()
    live.app.state.broadcaster.providers["test"] = prov
    a, b = channel(live, "A"), channel(live, "B")
    e = schedule_live(live, short_video, [a, b])
    bc = live.app.state.broadcaster
    assert bc.prime(e["bid"]) and bc.wait(e["bid"]) is None
    assert live.delete(f"/api/channels/{a}").json()["entries_changed"] == 1
    assert prov.cancelled == 1
    with live.app.state.session_factory() as db:
        dests = db.query(BroadcastDestination).filter_by(broadcast_id=e["bid"]).all()
        assert [d.channel_id for d in dests] == [b] and dests[0].status == "primed"


@needs_ffmpeg
def test_a_channel_on_air_cannot_be_removed(live, short_video):
    a = channel(live)
    e = schedule_live(live, short_video, [a])
    with live.app.state.session_factory() as db:
        db.get(Broadcast, e["bid"]).status = "live"
        db.commit()
    r = live.delete(f"/api/channels/{a}")
    assert r.status_code == 409 and "on air" in r.json()["detail"]


def test_sign_in_app_details_can_be_forgotten(owner):
    owner.put("/api/connect/apps/google", json={"client_id": "1234567890-abc.apps.googleusercontent.com", "client_secret": "GOCSPX-x"})
    assert owner.get("/api/connect/apps").json()["google"]["configured"]
    assert owner.delete("/api/connect/apps/google").json() == {"configured": False}
    assert owner.get("/api/connect/apps").json()["google"] == {"configured": False, "client_id": None}
    assert owner.post("/api/connect/youtube/start").status_code == 409
    assert owner.delete("/api/connect/apps/twitter").status_code == 404


# ---- people --------------------------------------------------------------------------------------

def test_a_person_can_be_renamed_and_removed_and_is_signed_out(app, owner):
    add_person(owner, "p@example.org", "producer")
    producer = signed_in(app, "p@example.org")
    pid = next(p["user_id"] for p in owner.get("/api/people").json() if p["email"] == "p@example.org")
    assert owner.patch(f"/api/people/{pid}", json={"name": "Pat"}).json()["name"] == "Pat"
    assert owner.delete(f"/api/people/{pid}").json() == {"ok": True}
    assert [p["email"] for p in owner.get("/api/people").json()] == ["owner@example.org"]
    assert producer.get("/api/auth/me").status_code == 401
    again = TestClient(app).post("/api/auth/login", json={"email": "p@example.org", "password": PASSWORD})
    assert again.status_code == 403  # the account stays, but it has no place in this organization any more


def test_people_cannot_remove_themselves_or_the_last_owner(app, owner):
    me = owner.get("/api/people").json()[0]["user_id"]
    assert owner.delete(f"/api/people/{me}").status_code == 409
    add_person(owner, "a@example.org", "admin")
    admin = signed_in(app, "a@example.org")
    assert admin.delete(f"/api/people/{me}").status_code == 403  # only an owner removes an owner
    assert admin.patch(f"/api/people/{me}", json={"name": "x"}).status_code == 403


# ---- content and library -------------------------------------------------------------------------

def test_archiving_content_cancels_whats_scheduled_and_restoring_brings_it_back(owner):
    a = channel(owner)
    e = scheduled(owner, [a])
    cid = e["content_id"]
    r = owner.post(f"/api/content/{cid}/archive").json()
    assert r["archived_at"] and r["revisions"][0]["approved"]  # nothing is deleted
    got = entry(owner, e["id"])
    assert got["status"] == "cancelled" and "archived" in got["note"]
    assert owner.post(f"/api/content/{cid}/revisions", json={"body": "x"}).status_code == 409
    assert owner.post("/api/calendar", json={"content_id": cid, "rev": 1, "scheduled_at": WHEN}).status_code == 409
    assert owner.post(f"/api/content/{cid}/restore").json()["archived_at"] is None
    assert entry(owner, e["id"])["status"] == "cancelled"  # schedule it again on purpose
    assert owner.post("/api/calendar", json={"content_id": cid, "rev": 1, "scheduled_at": WHEN}).status_code == 201


def test_content_being_sent_cannot_be_archived(owner):
    e = scheduled(owner, [channel(owner)])
    with owner.app.state.session_factory() as db:
        db.get(CalendarEntry, e["id"]).status = "publishing"
        db.commit()
    assert owner.post(f"/api/content/{e['content_id']}/archive").status_code == 409


def test_contributors_cannot_archive(app, owner):
    e = scheduled(owner, [channel(owner)])
    add_person(owner, "c@example.org", "contributor")
    assert signed_in(app, "c@example.org").post(f"/api/content/{e['content_id']}/archive").status_code == 403


def test_a_library_item_can_be_renamed(owner):
    m = owner.post("/api/library", files={"file": ("a.txt", b"hello", "text/plain")}, data={"title": "Old"}).json()
    r = owner.patch(f"/api/library/{m['id']}", json={"title": "  New name "})
    assert r.json()["title"] == "New name" and r.json()["sha256"] == m["sha256"]
    assert owner.patch(f"/api/library/{m['id']}", json={"title": ""}).status_code == 422
