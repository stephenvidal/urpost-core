"""Church-wide defaults: neutral until an owner or admin says otherwise; everyone reads, only owner/admin change."""

from conftest import add_person, signed_in


def test_neutral_defaults_then_saved(owner):
    d = owner.get("/api/church").json()
    assert d["saved"] is False and d["service_name"] == "Weekly service" and "unday" not in d["service_name"]
    r = owner.put("/api/church", json={"service_name": "Saturday Celebration", "service_day": 5, "service_time": "11:30", "speaker": "Bishop Curtis", "timezone": "America/New_York"})
    assert r.status_code == 200, r.text
    me = owner.get("/api/auth/me").json()["org"]
    assert me["timezone"] == "America/New_York" and me["church"]["service_day"] == 5 and me["church"]["saved"]
    assert me["church"]["study_name"] == "Bible study"  # untouched fields keep their defaults


def test_bad_values_refused(owner):
    for body in ({"service_day": 9}, {"service_time": "25:00"}, {"service_name": " "}, {"timezone": "Mars/Base"}, {"default_privacy": "secret"}):
        assert owner.put("/api/church", json=body).status_code == 422, body
    assert owner.get("/api/church").json()["saved"] is False


def test_only_owner_or_admin_change(owner, app):
    add_person(owner, "viewer@x.org", "viewer")
    v = signed_in(app, "viewer@x.org")
    assert v.get("/api/church").status_code == 200
    assert v.put("/api/church", json={"service_day": 4}).status_code == 403
