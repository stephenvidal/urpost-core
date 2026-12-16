from datetime import timedelta

from test_creative import source
from test_series import channel
from urpostcore import postreach
from urpostcore.models import CalendarEntry, Channel, Delivery, Revision, now
from urpostcore.scope import Scope


def test_only_consistent_winners_in_same_channel_and_format():
    base = now().replace(hour=9)
    samples = [(1, "quote", base - timedelta(days=i), 4) for i in range(3)]
    samples.extend([(1, "quote", base + timedelta(hours=9) - timedelta(days=i), 10) for i in range(2)])
    assert not postreach.compare(samples * 10)
    assert not postreach.compare(samples + [(2, "quote", base + timedelta(hours=9, days=1), 10)])
    assert not postreach.compare(samples + [(1, "clip", base + timedelta(hours=9, days=1), 10)])
    assert postreach.compare(samples + [(1, "quote", base + timedelta(hours=9, days=1), 10)])[0]["best"] == {
        "hour": 18, "days": 3, "median": 10}


def test_reads_once_after_seven_days_and_preserves_receipt(owner, app, monkeypatch):
    url, pin = source(owner)
    post = owner.post(url + "/draft", json={**pin, "first": 0, "last": 1, "kind": "quote"}).json()["content_id"]
    ch = channel(owner)
    initial = now()
    with app.state.session_factory() as db:
        scope = Scope(db, 1)
        channel_row = scope.get(Channel, ch)
        channel_row.provider, channel_row.status = "instagram", "connected"
        channel_row.sealed = app.state.box.seal({"token": "fake"})
        rev = scope.one(Revision, Revision.content_id == post)
        entry = scope.add(CalendarEntry(content_id=post, revision_id=rev.id, status="published", scheduled_at=initial))
        scope.add(Delivery(entry_id=entry.id, channel_id=ch, revision_id=rev.id, sent_at=initial,
                           external_id="42", status="sent", detail={"keep": True}))
        db.commit()
    calls = []
    monkeypatch.setattr(postreach, "meta_totals", lambda *args: calls.append(args) or (12, 3))
    for days in (6, 7, 7):
        postreach.readings(app.state.reach, initial + timedelta(days=days))
    assert len(calls) == 1
    with app.state.session_factory() as db:
        d = Scope(db, 1).one(Delivery)
        assert d.detail["keep"] and d.detail["studio7"]["comments"] == 3 and d.status == "sent"
    assert owner.get("/api/insights").json()["post_times"]["measured"] == 1
