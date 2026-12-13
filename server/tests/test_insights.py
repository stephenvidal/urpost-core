from datetime import timedelta

from conftest import add_person, signed_in
from sample_insights import add_history
from test_addons import upload
from urpostcore import insights
from urpostcore.models import Broadcast, Channel, Series
from urpostcore.scope import Scope


def setup(owner, scope):
    m = upload(owner)
    channel = scope.add(Channel(name="Church", provider="youtube", status="connected"))
    series = scope.add(Series(name="Sunday", weekday=6, time="10:30"))
    rows = add_history(scope, series, channel, m["id"])
    scope.db.commit()
    return rows


def test_only_like_for_like_readings(owner, app):
    from urpostcore.models import Organization
    with app.state.session_factory() as db:
        db.get(Organization, 1).timezone = "America/New_York"
        db.commit()
    assert owner.get("/api/insights").json()["groups"] == []
    with app.state.session_factory() as db:
        scope = Scope(db, 1)
        readings = setup(owner, scope)
        group = insights.report(scope)[0][0]
        assert group["before"] == 101 and group["recent"] == 121 and group["difference"] == 20
        row = readings[-1]
        for key, value in (("views_at", None), ("views_at", row.views_at - timedelta(days=1)), ("views", None),
                           ("error", "missing"), ("provider", "facebook"), ("reads", 3)):
            old = getattr(row, key)
            setattr(row, key, value)
            db.flush()
            assert insights.report(scope) == ([], 5)
            setattr(row, key, old)
        scope.get(Broadcast, row.broadcast_id).privacy = "unlisted"
        db.flush()
        assert insights.report(scope)[0] == []


def test_human_evidence_writes_a_draft_only(owner, app):
    with app.state.session_factory() as db:
        setup(owner, Scope(db, 1))
    group = owner.get("/api/insights").json()["groups"][0]
    data = {"observation": group["id"], "idea": 0, "question": "Is this clear?", "method": "Ask two readers"}
    path = "/api/insights/experiments"
    add_person(owner, "viewer@example.org", "viewer")
    assert signed_in(app, "viewer@example.org").post(path, json=data).status_code == 403
    assert owner.post(path, json=data).status_code == 201
    assert owner.post(path, json=data).status_code == 409
    resource = path + "/" + group["id"]
    rule = "Open with the time and the invitation."
    assert owner.post(resource + "/propose", json={"version": 1, "rule": rule}).status_code == 409
    res = owner.post(resource + "/outcome", json={"version": 1, "note": "Two could say when", "outcome": "helpful"})
    assert res.status_code == 200, res.text
    assert owner.post(resource + "/propose", json={"version": 2, "rule": rule}).status_code == 200
    voice = owner.get("/api/brand").json()
    assert rule in voice["draft"]["data"]["learned"] and not voice["approved"]
