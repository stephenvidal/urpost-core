from conftest import add_person, signed_in


def test_readiness_lists_what_is_missing_and_is_owner_admin_only(app, owner):
    rows = {r["key"]: r for r in owner.get("/api/cutover").json()["rows"]}
    assert owner.get("/api/cutover").json()["ready"] is False
    assert rows["address"]["state"] == "todo" and rows["channels"]["state"] == "todo"
    assert rows["alerts"]["state"] == "todo" and rows["preflight"]["state"] == "todo"
    add_person(owner, "viewer@example.org", "viewer")
    assert signed_in(app, "viewer@example.org").get("/api/cutover").status_code == 403


def test_readiness_turns_green_as_things_are_set_up(app, owner):
    r = owner.put("/api/alerts/settings", json={"kinds": {}, "telegram": {"enabled": True, "chat_id": "1", "chat_name": "t", "token": "123:abc"},
                                                "email": {"enabled": False, "host": "", "port": 587, "security": "starttls", "user": "", "sender": "", "to": [], "password": None}})
    assert r.status_code == 200, r.text
    owner.post("/api/heartbeat/token")
    rows = {r["key"]: r for r in owner.get("/api/cutover").json()["rows"]}
    assert rows["alerts"]["state"] == "ok" and rows["heartbeat"]["state"] == "ok"
