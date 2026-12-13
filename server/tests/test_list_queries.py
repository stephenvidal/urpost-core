"""A fixed read budget for the working set, including authentication and organization isolation."""
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import event

from urpostcore.models import (Approval, CalendarEntry, ContentItem, ContentPlan, Delivery, Organization, Revision, Series, Slot)
from urpostcore.scope import Scope
from test_series import channel


def reads(app, client, *urls):
    statements = []

    def record(conn, cursor, statement, parameters, context, executemany):
        if statement.lstrip().upper().startswith("SELECT"):
            statements.append(statement)

    event.listen(app.state.engine, "before_cursor_execute", record)
    try:
        responses = [client.get(path) for path in urls]
        for response in responses:
            assert response.status_code == 200, response.text[:150]
        return [r.json() for r in responses], statements
    finally:
        event.remove(app.state.engine, "before_cursor_execute", record)


def test_work_list_reads_stay_bounded_and_scoped_at_500_items(app, owner):
    a, b = channel(owner, "South"), channel(owner, "North")
    at = datetime(2031, 3, 10, 10, tzinfo=timezone.utc)
    with app.state.session_factory() as db:
        scope = Scope(db, 1)
        plan = scope.add(ContentPlan(name="Easter", starts_on=at, ends_on=at + timedelta(days=30)))
        foreign = Organization(name="Elsewhere", slug="elsewhere")
        db.add(foreign)
        db.flush()
        other = Scope(db, foreign.id)
        private = other.add(ContentItem(kind="post", title="Private", created_by=1))
        secret = other.add(Revision(content_id=private.id, rev=1, body="Other church", author_id=1))
        other.add(Approval(revision_id=secret.id, approved_by=1))
        other.add(CalendarEntry(content_id=private.id, revision_id=secret.id, scheduled_at=at, created_by=1))
        other.add(Series(name="Private series", weekday=5, time="10:00"))
        with pytest.raises(TypeError):
            scope.columns(Revision, fields=(ContentItem.title,))
        items = [ContentItem(org_id=1, kind="post", title=f"Week {i}", created_by=1, plan_id=plan.id,
                             archived_at=at if i == 0 else None) for i in range(500)]
        db.add_all(items)
        db.flush()
        revs = [Revision(org_id=1, content_id=x.id, rev=r, author_id=1, body=f"Word {r}") for x in items for r in range(1, 4)]
        db.add_all(revs)
        db.flush()
        approved = revs[1::3]
        db.add_all([Approval(org_id=1, revision_id=r.id, approved_by=1) for r in approved])
        entries = [CalendarEntry(org_id=1, content_id=r.content_id, revision_id=r.id, created_by=1,
                                 scheduled_at=at + timedelta(days=i), destinations=[a, b],
                                 status="partial" if i % 2 else "held") for i, r in enumerate(approved)]
        db.add_all(entries)
        db.flush()
        for e in entries[1::2]:
            for ch, status in ((a, "sent"), (b, "unknown")):
                db.add(Delivery(org_id=1, entry_id=e.id, channel_id=ch, revision_id=e.revision_id, status=status))
        db.commit()
    (content, calendar), sql = reads(app, owner, "/api/content", "/api/calendar")
    assert len(content) == len(calendar) == 500
    assert len(sql) <= 20
    assert sum("FROM approvals" in q for q in sql) == 1
    assert all("air_snapshot" not in q for q in sql)
    assert content[0]["title"] == "Week 499" and content[-1]["title"] == "Week 0"
    assert all(c["content_plan"]["items"] == 499 and c["latest_approved_rev"] == 2 and c["latest_rev"] == 3 for c in content)
    assert all(e["rev"] == 2 for e in calendar)
    assert [d["status"] for d in calendar[-1]["deliveries"]] == ["sent", "unknown"]
    assert calendar[0]["status"] == "held"
    assert owner.get(f"/api/content/{content[0]['id']}").json() == content[0]
    assert owner.get("/api/series").json() == []
    assert owner.get("/api/plans").json() == [content[0]["content_plan"]]
    assert owner.get("/api/calendar", params={"since": at.isoformat(), "until": (at + timedelta(days=2)).isoformat()}).json() == calendar[:2]


def test_series_with_reservations_use_one_read_per_table(app, owner):
    at = datetime.now(timezone.utc) + timedelta(days=7)
    with app.state.session_factory() as db:
        scope = Scope(db, 1)
        for i in range(16):
            series = scope.add(Series(name=f"Series {i}", time="09:00", weekday=5, default_title="Morning {date}"))
            for j in range(10):
                x = scope.add(Slot(series_id=series.id, scheduled_at=at + timedelta(days=j * 7), prefill_title=f"Sunday {j}"))
                if j > 1:
                    continue
                c = scope.add(ContentItem(title="Initial", kind="broadcast", series_id=series.id, slot_id=x.id, created_by=1))
                first = scope.add(Revision(content_id=c.id, rev=1, title="Approved", body="", author_id=1))
                scope.add(Revision(content_id=c.id, rev=2, title="Later edit", body="", author_id=1))
                if j == 0:
                    x.status = "filled"
                    x.entry_id = scope.add(CalendarEntry(content_id=c.id, revision_id=first.id, created_by=1,
                                                          scheduled_at=x.scheduled_at)).id
        db.commit()
    (series,), sql = reads(app, owner, "/api/series")
    assert len(sql) <= 12
    assert len(series) == 16
    for row in series:
        slots = row["slots"]
        assert len(slots) == 8 and len(row["tagged"]) == 2
        assert slots[0]["title"] == "Approved" and slots[1]["chosen"]["title"] == "Later edit"
        assert slots[-1]["default_title"] == "Sunday 7" and slots[-1]["details_key"]


def test_compact_view_retains_source_approvals_and_latest_with_full_history_on_demand(owner):
    first = owner.post("/api/content", json={"title": "News", "body": "First"}).json()
    path = f"/api/content/{first['id']}"
    for rev in range(2, 9):
        assert owner.post(path + "/revisions", json={"body": f"Draft {rev}"}).status_code == 201
        if rev in (3, 6):
            assert owner.post(path + f"/revisions/{rev}/approve").status_code == 200
    (rows,), sql = reads(owner.app, owner, "/api/content?compact=true")
    assert len(sql) <= 10
    current = rows[0]
    assert current["more_history"] and current["latest_approved_rev"] == 6 and current["latest_rev"] == 8
    assert [r["rev"] for r in current["revisions"]] == [1, 3, 6, 8]
    full = owner.get(path).json()
    assert full == owner.get("/api/content").json()[0]
    assert len(full["revisions"]) == 8
    assert all(r in full["revisions"] for r in current["revisions"])
