"""The website article (docs/SERMON-ARTICLE-STANDARD.md): layout, the checks a machine can make, the checklist, and the
add-on end to end with a fake AI. The transcript below is made-up test text, not a real service."""

import copy
import json
import sys
from pathlib import Path

import pytest

from test_drafts_addon import FakeAI, app, drafts_client, keys, recording_with_transcript, set_ai, turn_on  # noqa: F401

sys.path.insert(0, str(Path(__file__).parents[2] / "addons" / "drafts"))
import article  # noqa: E402
import drafts_addon as da  # noqa: E402

SENTENCES = [
    "We are in Colossians chapter three this evening and the question is whether you only say you have the mind of Christ.",
    "Knowledge of Scripture that never becomes operation leaves a believer religious but not spiritual.",
    "Romans eight says to be carnally minded is death but to be spiritually minded is life and peace.",
    "Set your affection on things above and not on things on the earth.",
    "The secret place is not a slogan, it is where the deeper things of God are learned.",
]


def long_segments(minutes=40):
    out, t = [], 0.0
    while t < minutes * 60:
        text = SENTENCES[int(t // 15) % len(SENTENCES)] + " " + " ".join(f"word{int(t)}x{i}" for i in range(30))
        out.append({"start": t, "end": t + 15, "text": text})
        t += 15
    return out


def para(n):
    return " ".join(["Faithful sentence of the article."] * (n // 4))


ANSWER = {
    "title": "From Religion To Spiritual Operation", "excerpt": " ".join(["summary"] * 40), "service_type": "Bible Study",
    "speaker": None, "primary_scripture": "Colossians 3:1", "supporting_scriptures": ["Romans 8:6-8", "Jude 4", "Romans 40:2"],
    "topics": ["spiritual growth"], "continues": True, "continuation_note": "The study continues in the next session.",
    "headings": {"opening": "", "glance": "", "scripture": "", "highlights": "", "reflection": "", "chapters": ""},
    "opening": para(120), "glance": para(150), "central_message": "Knowledge must become operation.",
    "scripture_foundation": para(200), "scripture_excerpt": {"reference": "Colossians 3:1 (KJV)", "text": "If ye then be risen with Christ, seek those things which are above."},
    "themes": [{"heading": f"Theme {i}", "body": para(200)} for i in range(4)],
    "highlights": [
        {"takeaway": "Knowledge must become operation.", "explanation": "x", "at": 30, "quote": "Set your affection on things above and not on things on the earth."},
        {"takeaway": "The secret place teaches.", "explanation": "y", "at": 100, "quote": "Jesus told everyone to ignore the secret place entirely."},  # never said
        {"takeaway": "Mind decides life or death.", "explanation": "z", "at": 99999, "quote": None},  # outside the recording
    ],
    "questions": ["Am I applying Scripture?", "What shapes my thoughts?", "How do I seek Christ?"], "challenge": "Pray for ten minutes daily.",
    "chapters": [{"at": 100 + i * 300, "title": f"Chapter {i}"} for i in range(5)] + [{"at": 5000, "title": "Past the end"}],
    "review_flags": [{"where": "12:00", "issue": "the speaker's word is unclear"}],
}


def built(**kw):
    return article.build(copy.deepcopy(ANSWER), long_segments(), recording_url="https://youtu.be/abc", service_date="October 14, 2026", **kw)


def test_quotes_must_be_in_the_transcript_and_get_their_real_time():
    b = built()
    assert "“Set your affection on things above and not on things on the earth.”" in b["body"]
    assert "ignore the secret place" not in b["body"]
    assert any("Left out a quotation" in n for n in b["notes"])
    assert any("outside the recording" in n for n in b["notes"])
    q = next(c for c in b["checklist"] if c["text"].startswith("Direct quotations"))
    assert q["status"] == "flag" and "1 quotation(s) kept" in q["detail"]
    assert article.find_quote("set your affection on things above and not on things on the earth", long_segments()) == 45.0  # taken from the transcript, not the AI's guess (30)
    assert "[00:45](https://youtu.be/abc?t=45s)" in b["body"]


def test_scripture_is_checked_and_a_bad_supporting_reference_is_dropped():
    b = built()
    assert b["meta"]["supporting_scriptures"] == ["Romans 8:6-8"]  # Jude isn't named in the recording, Romans 40 doesn't exist
    scripture = b["checklist"][1]
    assert scripture["status"] == "flag" and "Romans has 16 chapters" in scripture["detail"] and "Jude 4" in scripture["detail"]
    assert any("King James" in f for f in b["flags"])  # excerpt wording is for a person to check


def test_one_chapter_books_are_cited_by_verse():
    assert article.parse_refs("Jude 4 and Philemon 6 and Jude 1:4")[:3] == [("Jude", 1, "Jude 4"), ("Philemon", 1, "Philemon 6"), ("Jude", 1, "Jude 1:4")]
    assert article.check_scripture(["Jude 4"], "", "the book of jude says")[0] == ["Jude 4"]


def test_speech_recognition_spellings_do_not_fail_scripture_and_invented_quoted_words_are_flagged():
    assert article.check_scripture(["Romans 8:6-8"], "", "go to roman's chapter eight")[0] == ["Romans 8:6-8"]
    a = copy.deepcopy(ANSWER) | {"scripture_foundation": "He told them to speak to 'dry bones' and to 'set your affection on things above'. " + para(200)}
    b = article.build(a, long_segments())
    assert any("'dry bones'" in f for f in b["flags"]) and not any("set your affection" in f for f in b["flags"])


def test_the_continuation_note_closes_a_teaching_that_goes_on_and_kjv_is_not_doubled():
    b = built()
    assert b["body"].rstrip().endswith("*The study continues in the next session.*") is False  # chapters follow it
    assert "*The study continues in the next session.*" in b["body"]
    assert "— Colossians 3:1 (KJV)\n" in b["body"] and "(KJV) (KJV)" not in b["body"]


def test_chapters_stay_inside_the_recording_and_the_dead_ones_are_dropped():
    b = built()
    assert [c["at"] for c in b["meta"]["chapters"]] == [100, 400, 700, 1000, 1300]
    assert "- [01:40](https://youtu.be/abc?t=100s) — Chapter 0" in b["body"]


def test_checklist_never_marks_human_approval_or_judgement_as_done():
    b = built()
    assert len(b["checklist"]) == 12 and b["checklist"][-1]["status"] == "person"
    assert b["meta"]["review_status"] == "pending"
    assert {c["status"] for c in b["checklist"]} <= {"pass", "flag", "person"}
    assert b["checklist"][0]["status"] == b["checklist"][2]["status"] == "person"
    assert any("the speaker's word is unclear" in f for f in b["flags"])  # uncertainty is passed on, not smoothed over
    assert any("speaker isn't named" in f for f in b["flags"])


def test_a_teaching_that_continues_is_noted_and_missing_link_is_flagged():
    b = article.build(copy.deepcopy(ANSWER), long_segments())
    assert any("continues" in n for n in b["notes"]) and any("No recording link" in f for f in b["flags"])
    assert "](http" not in b["body"]


def test_an_incomplete_answer_is_refused():
    a = copy.deepcopy(ANSWER) | {"themes": ANSWER["themes"][:1]}
    with pytest.raises(ValueError):
        article.build(a, long_segments())


def test_a_short_message_is_held_not_padded():
    assert "so no article was written" in article.hold_reason(da_segments(), 0)
    assert article.hold_reason(long_segments(), 0) is None
    assert article.hold_reason(long_segments(), 39 * 60) is not None  # almost everything is opening


def da_segments():
    return [{"start": 0.0, "end": 30.0, "text": "Welcome, church."}]


def test_the_addon_writes_the_article_as_a_pending_draft(app, owner):  # noqa: F811
    m = recording_with_transcript(app, owner, long_segments())
    turn_on(owner, "ai-drafts")
    set_ai(owner)
    package = {"titles": ["A Title"], "description": "A description.", "clips": []}

    class Both(FakeAI):
        def write(self, system, prompt, schema=None):
            super().write(system, prompt, schema)
            return json.dumps(ANSWER if schema else package)

    ai = Both()
    owner.post("/api/jobs", json={"kind": "draft", "subject": {"media_id": m["id"]}, "payload": {"recording_url": "https://youtu.be/abc", "service_date": "October 14, 2026"}})
    assert da.work_once(drafts_client(app), lambda s: ai)
    job = owner.get("/api/jobs").json()[0]
    assert job["status"] == "succeeded" and job["result"]["article"] == "written"
    items = sorted(owner.get("/api/content").json(), key=lambda c: c["id"])
    art = items[-1]
    rev = art["revisions"][0]
    assert art["latest_approved_rev"] is None and rev["author_kind"] == "addon" and art["media_id"] is None
    ai_data = rev["data"]["ai"]
    assert ai_data["part"] == "article" and ai_data["article"]["review_status"] == "pending" and len(ai_data["checklist"]) == 12
    assert rev["body"].startswith("# From Religion To Spiritual Operation")
    assert "Set your affection" in ai.calls[1][1] and "Editorial rules" in ai.calls[1][0]


def test_an_article_that_cannot_be_written_never_fails_the_other_drafts(app, owner):  # noqa: F811
    m = recording_with_transcript(app, owner, long_segments())
    turn_on(owner, "ai-drafts")
    set_ai(owner)
    package = {"titles": ["A Title"], "description": "A description.", "clips": []}

    class Bad(FakeAI):
        def write(self, system, prompt, schema=None):
            if schema:
                raise da.AIError("The AI's answer was cut off", retry=False)
            return json.dumps(package)

    owner.post("/api/jobs", json={"kind": "draft", "subject": {"media_id": m["id"]}})
    assert da.work_once(drafts_client(app), lambda s: Bad())
    job = owner.get("/api/jobs").json()[0]
    assert job["status"] == "succeeded" and job["result"]["article"].startswith("not written") and len(owner.get("/api/content").json()) == 1


def test_a_short_service_is_held_and_says_why(app, owner):  # noqa: F811
    m = recording_with_transcript(app, owner)  # the three-sentence test transcript
    turn_on(owner, "ai-drafts")
    set_ai(owner)
    owner.post("/api/jobs", json={"kind": "draft", "subject": {"media_id": m["id"]}})
    ai = FakeAI()
    assert da.work_once(drafts_client(app), lambda s: ai)
    assert owner.get("/api/jobs").json()[0]["result"]["article"].startswith("held:") and len(ai.calls) == 1
