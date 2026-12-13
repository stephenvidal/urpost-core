from datetime import timedelta

from conftest import add_person, signed_in
from test_series import make_series
from urpostcore.models import now


def test_snapshot_and_date_exceptions_are_independent_and_atomic(owner):
    s = make_series(owner, default_description="Welcome {speaker} on {date}", default_speaker="Morgan",
                    air_defaults={"intro": "own", "closing": False})
    path = f"/api/series/{s['id']}"
    follow = {"lines": [{"purpose": "quote", "time": "09:30", "weekday": 3, "channels": s["destinations"]}]}
    assert owner.put(path + "/post-plan", json=follow).status_code == 200
    t = owner.post(path + "/templates", json={"name": "Standard week"}).json()
    assert t["air_defaults"]["closing"] is False and t["post_plan"]["lines"] == follow["lines"]
    weeks = [{"slot_id": x["id"], "expected_key": x["details_key"], "speaker": "Alex", "title": "Welcome"} for x in s["slots"][:2]]
    original = weeks[1]["expected_key"]
    weeks[1]["expected_key"] = "stale"
    assert owner.put(path + "/weeks", json={"weeks": weeks}).status_code == 409
    assert not owner.get("/api/series").json()[0]["slots"][0]["prefill_speaker"]
    weeks[1]["expected_key"] = original
    rows = owner.put(path + "/weeks", json={"weeks": weeks}).json()
    assert all(x["description"].startswith("Welcome Alex on ") for x in rows)
    copy = owner.post("/api/series", json={**t, "template_id": t["id"], "name": "Another", "weekday": 2}).json()
    assert copy["post_plan"] == t["post_plan"] and copy["default_speaker"] == "Morgan"
    assert not owner.get("/api/calendar").json()


def test_a_private_thread_never_approves_or_moves_between_revisions(app, owner):
    add_person(owner, "writer@example.org", "contributor")
    add_person(owner, "other@example.org", "producer")
    writer, other = signed_in(app, "writer@example.org"), signed_in(app, "other@example.org")
    url = "/api/team-work"
    uid = writer.get(url + "/roster").json()["me"]
    c = owner.post("/api/content", json={"title": "Draft", "body": "Example"}).json()
    task = {"task": "Review", "assignee": uid, "content_id": c["id"], "rev": 1, "due_at": (now()+timedelta(days=1)).isoformat()}
    r = owner.post(url, json=task)
    assert r.status_code == 201, r.text
    path = url + "/" + str(r.json()["id"]) + "/feedback"
    assert other.get(url).json() == [] and other.post(path, json={"action": "done"}).status_code == 404
    assert writer.post(path, json={"action": "changes", "text": "Please check the time"}).status_code == 200
    assert writer.post(f"/api/content/{c['id']}/revisions/1/approve").status_code == 403
    owner.post(f"/api/content/{c['id']}/revisions", json={"body": "Updated"})
    assert writer.post(path, json={"action": "done"}).status_code == 409
    row = writer.get(url).json()[0]
    assert row["stale"] and row["rev"] == 1 and row["messages"][-1]["text"] == "Please check the time"
    assert owner.post(path, json={"action": "close"}).status_code == 200
