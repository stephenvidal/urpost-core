"""Paid suggestions must be reusable without hiding what a failed answer costs."""
from test_postai import fake_ai, with_key
from urpostcore import askai, writing
from urpostcore.models import WorkspaceNote
from urpostcore.scope import Scope

PATH = "/api/workspace/topics"
BODY = {"theme": "A welcoming table", "count": 2}


def test_estimate_is_local_and_simultaneous_requests_cannot_spend_twice(app, owner):
    with_key(owner)
    calls = []

    def answer(system, user):
        # A second tab arrives while the first is waiting for its answer.
        assert owner.post(PATH, json=BODY).status_code == 409
        return {"weeks": [{"title": "One more chair", "description": "Share a meal."}]}

    fake_ai(app, answer, calls)
    estimate = owner.post(PATH + "/estimate", json=BODY).json()
    assert 0 < estimate["estimate"] < estimate["remaining"] and not calls
    assert owner.post(PATH, json=BODY).json()["weeks"][0]["title"] == "One more chair"
    assert owner.post(PATH + "/estimate", json=BODY).json()["estimate"] == 0
    assert owner.post(PATH, json=BODY).json()["reused"] and len(calls) == 1
    assert owner.get("/api/ask/ai").json()["calls"] == 1


def test_invalid_answer_and_interrupted_request_are_counted_once(app, owner):
    with_key(owner)
    fake_ai(app, lambda *_: {"weeks": []})
    assert owner.post(PATH, json=BODY).status_code == 422
    assert owner.get("/api/ask/ai").json()["calls"] == 1
    with app.state.session_factory() as db:
        scope = Scope(db, 1)
        assert not scope.all(WorkspaceNote, WorkspaceNote.topic.in_(("writing_hold", "topic_ideas")))
        before = askai.spent(db, 1)
        scope.add(WorkspaceNote(topic="writing_hold", subject="interrupted", user_id=0, updated_by=1,
                                value={"maximum": 0.05, "month": askai._month(), "model": "example"}))
        db.commit()
        writing.reconcile(db)
        writing.reconcile(db)
        assert askai.spent(db, 1) == round(before + 0.05, 6)
        assert askai.calls(db, 1) == 2 and not scope.all(WorkspaceNote, WorkspaceNote.topic == "writing_hold")
