"""The short website post (docs/SERMON-ARTICLE-STANDARD.md): layout, the checks a machine can make, the checklist, the
add-on end to end with a fake AI, and linking the YouTube video afterwards. The transcript below is made-up test text."""

import copy
import json
import sys
from datetime import timedelta
from pathlib import Path

import pytest

from test_drafts_addon import FakeAI, app, drafts_client, keys, recording_with_transcript, set_ai, turn_on  # noqa: F401
from urpostcore import videolink
from urpostcore.models import Approval, Broadcast, BroadcastDestination, CalendarEntry, Channel, ContentItem, Delivery, Revision, now
from urpostcore.scope import Scope

sys.path.insert(0, str(Path(__file__).parents[2] / "addons" / "drafts"))
import article  # noqa: E402
import drafts_addon as da  # noqa: E402

SENTENCES = [
    "We are in Colossians chapter three this evening and the question is whether you only say you have the mind of Christ.",
    "Knowledge of Scripture that never becomes operation leaves a believer religious but not spiritual.",
    "Go to roman's chapter eight where to be carnally minded is death but to be spiritually minded is life and peace.",
    "Set your affection on things above and not on things on the earth.",
    "The secret place is not a slogan, it is where the deeper things of God are learned.",
    "If ye then be risen with Christ seek those things which are above where Christ sitteth on the right hand of God.",
]


def long_segments(minutes=40):
    out, t = [], 0.0
    while t < minutes * 60:
        text = SENTENCES[int(t // 15) % len(SENTENCES)] + " " + " ".join(f"word{int(t)}x{i}" for i in range(30))
        out.append({"start": t, "end": t + 15, "text": text})
        t += 15
    return out


ANSWER = {
    "title": "From Religion To Spiritual Operation", "excerpt": " ".join(["summary"] * 30), "service_type": "Bible Study",
    "speaker": None, "primary_scripture": "Colossians 3:1", "supporting_scriptures": ["Romans 8:6-8", "Jude 4", "Romans 40:2"],
    "topics": ["spiritual growth"], "continues": True, "continuation_note": "The study continues in the next session.",
    "big_idea": " ".join(["Knowing Scripture is not the same as living it."] * 6),
    "takeaways": [
        {"heading": "Knowledge must become operation.", "text": "Hearing is only the start.", "quote": "Set your affection on things above and not on things on the earth.",
         "evidence": SENTENCES[1], "evidence_at": 15},
        {"heading": "The secret place teaches", "text": "It is where the deeper things are learned.", "quote": "Jesus told everyone to ignore the secret place entirely.",  # never said
         "evidence": SENTENCES[4], "evidence_at": 60},
        {"heading": "Mind decides life or death", "text": "He told them to speak to 'dry bones' and to 'set your affection on things above'.", "quote": None,
         "evidence": SENTENCES[2], "evidence_at": 30},
        {"heading": "Choose it daily", "text": "A spiritual mind is a daily choice.", "quote": None, "evidence": SENTENCES[0], "evidence_at": 0},
    ],
    "verse": {"reference": "Colossians 3:1 (KJV)", "text": "If ye then be risen with Christ, seek those things which are above, where Christ sitteth on the right hand of God."},
    "question": "What shapes my thoughts?", "challenge": "Pray for ten minutes daily.",
    "chapters": [{"at": 100 + i * 300, "title": f"Chapter {i}"} for i in range(5)] + [{"at": 5000, "title": "Past the end"}],
    "review_flags": [{"where": "12:00", "issue": "the speaker's word is unclear"}],
}


def built(**kw):
    return article.build(copy.deepcopy(ANSWER), long_segments(), service_date="October 14, 2026", **kw)


def test_the_post_is_short_and_keeps_the_video_for_later():
    b = built()
    assert b["body"].startswith("# From Religion To Spiritual Operation") and 150 < b["meta"]["words"] < 400
    assert "## Remember this" in b["body"] and "## Verse to remember" in b["body"] and "— Colossians 3:1\n" in b["body"] and "KJV" not in b["body"]
    assert "{{" not in b["body"] and "Watch the full message" in b["body"] and "- 01:40 — Chapter 0" in b["body"]  # no link yet, plain times
    assert "{{video}}" in b["template"] and "{{t:100}}" in b["template"]
    assert "*The study continues in the next session.*" in b["body"]
    assert b["meta"]["video"] is None


def test_quotes_must_be_in_the_transcript():
    b = built()
    assert "“Set your affection on things above and not on things on the earth.”" in b["body"] and "ignore the secret place" not in b["body"]
    assert any("Left out a quotation" in n for n in b["notes"])
    q = next(c for c in b["checklist"] if c["text"].startswith("Quotes"))
    assert q["status"] == "flag"
    assert article.find_quote("set your affection on things above and not on things on the earth", long_segments()) == 45.0


def test_words_in_quotation_marks_must_have_been_said():
    b = built()
    assert any("'dry bones'" in f for f in b["flags"]) and not any("set your affection" in f for f in b["flags"])


def test_scripture_is_checked_and_speech_recognition_spellings_are_accepted():
    b = built()
    assert b["meta"]["supporting_scriptures"] == ["Romans 8:6-8"]  # roman's chapter eight counts; Jude isn't named; Romans 40 doesn't exist
    refs = b["checklist"][1]
    assert refs["status"] == "flag" and "Romans has 16 chapters" in refs["detail"] and "Jude 4" in refs["detail"]
    assert next(c for c in b["checklist"] if c["text"].startswith("Bible"))["status"] == "flag"
    assert article.parse_refs("Jude 4 and Philemon 6 and Jude 1:4")[:3] == [("Jude", 1, "Jude 4"), ("Philemon", 1, "Philemon 6"), ("Jude", 1, "Jude 1:4")]
    assert article.check_scripture(["Jude 4"], "", "the book of jude says")[0] == ["Jude 4"]


def test_chapters_stay_inside_the_recording():
    assert [c["at"] for c in built()["meta"]["chapters"]] == [100, 400, 700, 1000, 1300]


def test_the_checklist_is_short_and_never_ticks_a_persons_part():
    b = built()
    assert len(b["checklist"]) == 7 and b["checklist"][-1]["status"] == "person" and b["checklist"][0]["status"] == "pass"
    assert next(c for c in b["checklist"] if "YouTube" in c["text"])["status"] == "wait"
    assert any("the speaker's word is unclear" in f for f in b["flags"]) and any("speaker isn't named" in f for f in b["flags"])


def clean_answer():
    """An answer that passes every check: only what a person must do is left."""
    a = copy.deepcopy(ANSWER) | {"supporting_scriptures": ["Romans 8:6-8"], "review_flags": [], "speaker": "Bishop Test"}
    a["takeaways"][1]["quote"] = None
    a["takeaways"][2]["text"] = "He told them to set their affection on things above."
    a["takeaways"][0]["quote"] = "Set your affection on things above and not on things on the earth."
    return a


def test_takeaways_must_be_backed_by_the_transcript_and_the_verse_must_be_what_was_read():
    a = clean_answer()
    a["takeaways"][3]["evidence"] = "Angels will carry every believer home on Sunday."
    a["verse"] = {"reference": "John 3:16", "text": "For God so loved the world that he gave his only begotten Son."}
    b = article.build(a, long_segments(), service_date="October 14, 2026")
    assert any("Choose it daily" in i for i in b["issues"]) and any("John 3:16" in i for i in b["issues"])
    assert b["checklist"][0]["status"] == "flag" and "## Verse to remember" not in b["body"]


def test_a_clean_post_is_green_except_for_the_person_and_the_video():
    b = article.build(clean_answer(), long_segments(), service_date="October 14, 2026")
    assert b["issues"] == [] and b["flags"] == []
    assert [c["status"] for c in b["checklist"]] == ["pass", "pass", "pass", "pass", "pass", "wait", "person"]


def test_the_speaker_comes_from_brand_voice_and_the_date_waits_for_the_video():
    a = clean_answer() | {"speaker": None}
    b = article.build(a, long_segments(), default_speaker="Bishop Marlon Curtis")
    assert b["meta"]["speaker"] == "Bishop Marlon Curtis" and "Bishop Marlon Curtis" in b["body"] and "{{" not in b["body"]
    assert "{{date}}" in b["template"] and "· {{" not in b["body"]
    detail = next(c for c in b["checklist"] if c["text"].startswith("Title"))
    assert detail["status"] == "wait" and "Brand voice" in detail["detail"]
    assert article.build(a, long_segments())["checklist"][4]["status"] == "flag"  # no speaker anywhere: only a person can supply it


def test_an_incomplete_answer_is_refused_and_a_short_message_is_held():
    with pytest.raises(ValueError):
        article.build(copy.deepcopy(ANSWER) | {"takeaways": ANSWER["takeaways"][:1]}, long_segments())
    assert "so no article was written" in article.hold_reason([{"start": 0.0, "end": 30.0, "text": "Welcome, church."}], 0)
    assert article.hold_reason(long_segments(), 0) is None and article.hold_reason(long_segments(), 39 * 60) is not None


def test_the_addons_plain_text_and_cores_linked_text_agree():
    b = built()
    assert article.render(b["template"], "") == b["body"]
    linked = videolink.render(b["template"], "https://www.youtube.com/watch?v=abc")
    assert article.render(b["template"], "https://www.youtube.com/watch?v=abc") == linked
    assert "\nhttps://www.youtube.com/watch?v=abc\n" in linked and "[01:40](https://www.youtube.com/watch?v=abc&t=100s)" in linked


# ---- end to end -----------------------------------------------------------------------------------------
def write_article(app, owner, answer=None):  # noqa: F811
    m = recording_with_transcript(app, owner, long_segments())
    turn_on(owner, "ai-drafts")
    set_ai(owner)
    package = {"titles": ["A Title"], "description": "A description.", "clips": []}

    class Both(FakeAI):
        def write(self, system, prompt, schema=None):
            super().write(system, prompt, schema)
            return json.dumps((answer or ANSWER) if schema else package)

    ai = Both()
    owner.post("/api/jobs", json={"kind": "draft", "subject": {"media_id": m["id"]}, "payload": {"parts": ["video", "clips", "post"], "service_date": "October 14, 2026"}})
    assert da.work_once(drafts_client(app), lambda s: ai)
    return m, ai


def test_the_addon_writes_the_post_as_a_pending_draft(app, owner):  # noqa: F811
    m, ai = write_article(app, owner)
    job = owner.get("/api/jobs").json()[0]
    assert job["status"] == "succeeded" and job["result"]["article"] == "written"
    art = sorted(owner.get("/api/content").json(), key=lambda c: c["id"])[-1]
    rev = art["revisions"][0]
    assert art["latest_approved_rev"] is None and rev["author_kind"] == "addon"
    data = rev["data"]["ai"]
    assert data["part"] == "article" and data["recording_id"] == m["id"] and len(data["checklist"]) == 7 and "{{video}}" in data["article"]["template"]
    assert "{{" not in rev["body"] and "Set your affection" in ai.calls[1][1] and "Rules:" in ai.calls[1][0]


def test_the_ai_rewrites_until_the_checks_pass_and_the_best_answer_is_kept(app, owner):  # noqa: F811
    seen = []
    first, second = copy.deepcopy(ANSWER), clean_answer()

    class Fixes(FakeAI):
        def write(self, system, prompt, schema=None):
            super().write(system, prompt, schema)
            if not schema:
                return json.dumps({"titles": ["A Title"], "description": "A description.", "clips": []})
            seen.append(prompt)
            return json.dumps(first if len(seen) == 1 else second)

    m = recording_with_transcript(app, owner, long_segments())
    turn_on(owner, "ai-drafts")
    set_ai(owner)
    owner.post("/api/jobs", json={"kind": "draft", "subject": {"media_id": m["id"]}, "payload": {"parts": ["video", "clips", "post"]}})
    assert da.work_once(drafts_client(app), lambda s: Fixes())
    assert len(seen) == 2 and "found these problems" in seen[1] and "dry bones" in seen[1]  # the checks' own words go back to the AI
    art = sorted(owner.get("/api/content").json(), key=lambda c: c["id"])[-1]["revisions"][0]["data"]["ai"]
    assert art["flags"] == [] and art["article"]["revisions"] == 1


def test_a_post_that_stays_flagged_after_the_rewrites_says_so(app, owner):  # noqa: F811
    calls = []

    class Stubborn(FakeAI):
        def write(self, system, prompt, schema=None):
            if not schema:
                return json.dumps({"titles": ["A Title"], "description": "A description.", "clips": []})
            calls.append(1)
            return json.dumps(ANSWER)

    m = recording_with_transcript(app, owner, long_segments())
    turn_on(owner, "ai-drafts")
    set_ai(owner)
    owner.post("/api/jobs", json={"kind": "draft", "subject": {"media_id": m["id"]}, "payload": {"parts": ["video", "clips", "post"]}})
    assert da.work_once(drafts_client(app), lambda s: Stubborn())
    assert len(calls) == article.REVISIONS + 1  # never loops forever
    ai = sorted(owner.get("/api/content").json(), key=lambda c: c["id"])[-1]["revisions"][0]["data"]["ai"]
    assert ai["flags"] and any(c["status"] == "flag" for c in ai["checklist"])


def test_an_article_that_cannot_be_written_never_fails_the_other_drafts(app, owner):  # noqa: F811
    m = recording_with_transcript(app, owner, long_segments())
    turn_on(owner, "ai-drafts")
    set_ai(owner)

    class Bad(FakeAI):
        def write(self, system, prompt, schema=None):
            if schema:
                raise da.AIError("The AI's answer was cut off", retry=False)
            return json.dumps({"titles": ["A Title"], "description": "A description.", "clips": []})

    owner.post("/api/jobs", json={"kind": "draft", "subject": {"media_id": m["id"]}, "payload": {"parts": ["video", "clips", "post"]}})
    assert da.work_once(drafts_client(app), lambda s: Bad())
    job = owner.get("/api/jobs").json()[0]
    assert job["status"] == "succeeded" and job["result"]["article"].startswith("not written") and len(owner.get("/api/content").json()) == 1


def test_a_short_service_is_held_and_says_why(app, owner):  # noqa: F811
    m = recording_with_transcript(app, owner)
    turn_on(owner, "ai-drafts")
    set_ai(owner)
    owner.post("/api/jobs", json={"kind": "draft", "subject": {"media_id": m["id"]}, "payload": {"parts": ["video", "clips", "post"]}})
    ai = FakeAI()
    assert da.work_once(drafts_client(app), lambda s: ai)
    assert owner.get("/api/jobs").json()[0]["result"]["article"].startswith("held:") and len(ai.calls) == 1


# ---- the video link ---------------------------------------------------------------------------------------
def schedule_live(app, owner, media_id, privacy="public", status="scheduled", provider="youtube"):  # noqa: F811
    """A live broadcast of the recording with a YouTube event already made for it."""
    with app.state.session_factory() as db:
        item = db.query(ContentItem).filter(ContentItem.media_id == media_id).first()
        org_id = db.query(Revision).first().org_id
        rev = Revision(org_id=org_id, content_id=item.id if item else 1, rev=99 + db.query(Revision).count(), body="x", author_kind="user")
        ch = Channel(org_id=org_id, provider=provider, name="Church YouTube")
        db.add_all([rev, ch])
        db.flush()
        e = CalendarEntry(org_id=org_id, content_id=rev.content_id, revision_id=rev.id, scheduled_at=now() + timedelta(days=1), privacy=privacy)
        db.add(e)
        db.flush()
        b = Broadcast(org_id=org_id, entry_id=e.id, revision_id=rev.id, media_id=media_id, publish_at=e.scheduled_at, privacy=privacy, status=status)
        db.add(b)
        db.flush()
        db.add(BroadcastDestination(org_id=org_id, broadcast_id=b.id, channel_id=ch.id, status="primed", external_id="vid123",
                                    watch_url="https://www.youtube.com/watch?v=vid123"))
        db.commit()
        return org_id


def link(app, org_id):
    with app.state.session_factory() as db:
        n = videolink.link_org(Scope(db, org_id))
        db.commit()
        return n


def post_revisions(owner):
    art = sorted(owner.get("/api/content").json(), key=lambda c: c["id"])[-1]
    return art, art["revisions"]


def test_the_video_is_linked_by_a_new_unapproved_revision_once_it_exists(app, owner):  # noqa: F811
    m, _ = write_article(app, owner)
    org = 1
    assert link(app, org) == 0  # no video yet: nothing to do
    schedule_live(app, owner, m["id"])
    assert link(app, org) == 1 and link(app, org) == 0  # once only
    art, revs = post_revisions(owner)
    assert [r["rev"] for r in revs] == [1, 2] and art["latest_approved_rev"] is None
    first, second = revs
    assert "{{" not in first["body"] and "youtube.com" not in first["body"]  # the first revision never changes
    assert "https://www.youtube.com/watch?v=vid123" in second["body"] and "&t=100s)" in second["body"]
    assert second["author_kind"] == "system" and second["data"]["ai"]["article"]["video"]["source"] == "live"
    assert "{{" not in second["body"] and second["data"]["ai"]["article"]["service_date"] and second["data"]["ai"]["article"]["service_date"] in second["body"]
    assert next(c for c in second["data"]["ai"]["checklist"] if c["text"].startswith("Title"))["status"] in ("pass", "flag")
    assert next(c for c in second["data"]["ai"]["checklist"] if "YouTube" in c["text"])["status"] == "pass"


def test_a_private_or_other_platform_video_is_not_linked(app, owner):  # noqa: F811
    m, _ = write_article(app, owner)
    schedule_live(app, owner, m["id"], privacy="private")
    schedule_live(app, owner, m["id"], provider="facebook")
    assert link(app, 1) == 0


def test_an_edited_or_approved_post_is_left_alone(app, owner):  # noqa: F811
    m, _ = write_article(app, owner)
    schedule_live(app, owner, m["id"])
    art, revs = post_revisions(owner)
    assert owner.post(f"/api/content/{art['id']}/revisions/1/approve").status_code == 200
    assert link(app, 1) == 0  # approved: never changed
    art2, revs2 = post_revisions(owner)
    assert len(revs2) == 1


def test_a_post_a_person_edited_is_left_alone(app, owner):  # noqa: F811
    m, _ = write_article(app, owner)
    art, revs = post_revisions(owner)
    assert owner.post(f"/api/content/{art['id']}/revisions", json={"body": "My own words."}).status_code in (200, 201)
    schedule_live(app, owner, m["id"])
    assert link(app, 1) == 0
