"""Brand voice: versions a person approves, and what the AI drafts add-on receives."""

from __future__ import annotations

import sys
from pathlib import Path

from conftest import add_person, signed_in
from test_addons import addon_client, make_token
from urpostcore import addons, brand, models

sys.path.insert(0, str(Path(__file__).parents[2] / "addons" / "drafts"))
import drafts_addon as da  # noqa: E402

RORE = {
    "name": "Realms of Revelation Ecclesia", "also_known_as": ["Tribe of Fire", "RORE"],
    "speakers": [{"title": "Bishop", "name": "Marlon Curtis", "usual": True}],
    "voice": ["warm", "direct"], "avoid_words": ["amazing"],
    "hashtags": {"policy": "few", "tags": ["TribeOfFire"]},
    "service": {"opening_min": 2, "closing": "a call to repentance with Acts 2:38"},
    "misheard": [{"heard": "Trabaphire", "correct": "Tribe of Fire"}],
    "platforms": {"youtube": "No hashtags in descriptions", "blog": "dropped: not a platform here"},
}


def start(owner, **data):
    r = owner.post("/api/brand/draft")
    assert r.status_code == 200, r.text
    d = r.json()["draft"]
    if data:
        r = owner.patch("/api/brand/draft", json={"data": {**d["data"], **data}, "expected_edits": d["edits"]})
        assert r.status_code == 200, r.text
    return r.json()["draft"]


def approve(owner, d):
    r = owner.post("/api/brand/draft/approve", json={"rev": d["rev"], "edits": d["edits"]})
    assert r.status_code == 200, r.text
    return r.json()


def test_nothing_yet_and_a_starter_named_after_the_organization(owner):
    s = owner.get("/api/brand").json()
    assert s["approved"] is None and s["draft"] is None and s["preview"] == "" and s["can"] == {"edit": True, "approve": True}
    d = start(owner)
    assert d["rev"] == 1 and d["status"] == "draft" and d["data"]["name"] == "RORE"


def test_a_draft_changes_nothing_until_a_person_approves_the_exact_version(app, owner):
    d = start(owner, **RORE)
    key = make_token(owner, scopes=["drafts.create"], kinds=())["token"]
    ai = addon_client(app, key)
    before = ai.get("/api/addon/brand").json()
    assert before["rev"] is None and "Tribe of Fire" not in before["block"] and before["opening_s"] == 0  # draft unused

    stale = owner.post("/api/brand/draft/approve", json={"rev": d["rev"], "edits": d["edits"] - 1})
    assert stale.status_code == 409 and "changed" in stale.json()["detail"]
    s = approve(owner, d)
    assert s["approved"]["rev"] == 1 and s["draft"] is None and s["approved"]["approved_by"] == "owner@example.org"
    assert s["approved"]["data"]["platforms"] == {"facebook": "", "instagram": "", "youtube": "No hashtags in descriptions"}

    got = ai.get("/api/addon/brand").json()
    assert got["rev"] == 1 and got["opening_s"] == 120 and got["avoid_words"] == ["amazing"]
    assert "Tribe of Fire" in got["block"] and "Trabaphire" in got["block"] and "Acts 2:38" in got["structure"]
    assert "#TribeOfFire" in got["block"]
    assert before["speaker"] == "" and got["speaker"] == "Bishop Marlon Curtis"  # who a post is credited to when the recording names nobody


def test_an_approved_version_never_changes_and_editing_makes_the_next_one(app, owner):
    approve(owner, start(owner, **RORE))
    d = start(owner)
    assert d["rev"] == 2 and d["based_on_rev"] == 1 and d["data"]["name"] == RORE["name"]  # a copy of the approved one
    owner.patch("/api/brand/draft", json={"data": {**d["data"], "name": "Changed"}, "expected_edits": d["edits"]})
    s = owner.get("/api/brand").json()
    assert s["approved"]["rev"] == 1 and s["approved"]["data"]["name"] == RORE["name"]
    assert "Changed" in s["preview"]  # the preview follows the draft being edited
    assert owner.patch("/api/brand/draft", json={"data": d["data"], "expected_edits": d["edits"]}).status_code == 409  # someone saved since

    approve(owner, s["draft"])
    s = owner.get("/api/brand").json()
    assert [(v["rev"], v["status"]) for v in s["history"]] == [(2, "approved"), (1, "superseded")]
    assert owner.delete("/api/brand/draft").status_code == 404
    start(owner)
    assert owner.delete("/api/brand/draft").json()["approved"]["rev"] == 2


def test_approving_tells_addons(app, owner):
    approve(owner, start(owner, **RORE))
    with app.state.session_factory() as db:
        assert [e.kind for e in db.query(models.Event).all()] == ["brand.approved"]


def test_who_may_edit_and_approve(app, owner):
    for email, role in (("p@x.org", "producer"), ("r@x.org", "reviewer"), ("v@x.org", "viewer")):
        add_person(owner, email, role)
    producer, reviewer, viewer = (signed_in(app, e) for e in ("p@x.org", "r@x.org", "v@x.org"))
    assert viewer.get("/api/brand").json()["can"] == {"edit": False, "approve": False}
    assert viewer.post("/api/brand/draft").status_code == 403 and reviewer.post("/api/brand/draft").status_code == 403
    d = start(producer, **RORE)
    assert producer.post("/api/brand/draft/approve", json={"rev": d["rev"], "edits": d["edits"]}).status_code == 403
    approve(owner, d)


def test_no_addon_can_approve_or_edit_the_brand_voice(app, owner):
    d = start(owner, **RORE)
    ai = addon_client(app, make_token(owner)["token"])  # every scope there is
    assert ai.post("/api/brand/draft/approve", json={"rev": d["rev"], "edits": d["edits"]}).status_code == 401
    assert ai.patch("/api/brand/draft", json={"data": {}}).status_code == 401
    assert addon_client(app, make_token(owner, scopes=["media.read"])["token"]).get("/api/addon/brand").status_code == 403


def test_another_organization_never_sees_it(app, owner):
    approve(owner, start(owner, **RORE))
    with app.state.session_factory() as db:
        org = models.Organization(slug="two", name="Two")
        db.add(org)
        db.flush()
        db.add(models.AddonToken(org_id=org.id, name="theirs", token_hash=addons.token_hash("upa_theirs"), scopes=["drafts.create"], kinds=[]))
        db.commit()
    theirs = addon_client(app, "upa_theirs").get("/api/addon/brand").json()
    assert theirs["rev"] is None and "Tribe of Fire" not in theirs["block"] and "Two" in theirs["block"]


def test_values_are_cleaned_not_refused(owner):
    d = start(owner, name="x" * 500, hashtags={"policy": "few", "tags": ["Tribe Of Fire", "#"]}, service={"opening_min": 99}, nonsense=1)
    assert len(d["data"]["name"]) < 500 and d["data"]["hashtags"]["tags"] == ["#TribeOfFire"]
    assert d["data"]["service"]["opening_min"] == 15 and "nonsense" not in d["data"]


def test_the_prompt_block_stays_short():
    big = brand.clean({**RORE, "do": ["y" * 200] * 12, "dont": ["z" * 200] * 12, "examples": [{"platform": "facebook", "text": "e" * 600}] * 4})
    assert len(brand.prompt_block(big)) <= brand.BLOCK_LIMIT


# ---- what the drafts add-on does with it ----------------------------------------------------------------
SEGMENTS = [{"start": 0.0, "end": 100.0, "text": "Welcome everybody, it is an amazing day."},
            {"start": 130.0, "end": 200.0, "text": "God is not finished with you."}]


def test_drafts_leave_out_the_opening_and_flag_words_to_avoid():
    answer = {"titles": ["An Amazing God"], "description": "A message.",
              "clips": [{"start": 10, "end": 40, "quote": "amazing day", "caption": "Amazing!"},
                        {"start": 130, "end": 160, "quote": "God is not finished with you", "caption": "Not done."}]}
    titles, _, clips, notes = da.check(answer, SEGMENTS, opening_s=120, avoid=["amazing"])
    assert [c["start"] for c in clips] == [130.0]
    assert any("opening" in n for n in notes) and any('"amazing"' in n and "title" in n for n in notes)
    assert titles == ["An Amazing God"]  # flagged for the reviewer, never silently rewritten


def test_ai_drafts_follow_the_approved_version_and_record_which(app, tmp_path):
    from fastapi.testclient import TestClient

    from conftest import setup_org
    from test_drafts_addon import ANSWER, FakeAI, drafts_client, recording_with_transcript, set_ai, turn_on
    from urpostcore.app import create_app
    from urpostcore.config import Settings
    from urpostcore.db import make_memory_engine

    keys = tmp_path / "keys"
    for slug in ("transcripts", "ai-drafts"):
        (keys / slug).mkdir(parents=True)
    app = create_app(Settings(_env_file=None, data_dir=tmp_path, publisher=False, addon_keys_dir=keys), engine=make_memory_engine())
    owner = setup_org(TestClient(app))
    approve(owner, start(owner, **{**RORE, "service": {"opening_min": 0.5}}))  # the first 30 s are the welcome
    m = recording_with_transcript(app, owner)
    turn_on(owner, "ai-drafts")
    set_ai(owner)
    owner.post("/api/jobs", json={"kind": "draft", "subject": {"media_id": m["id"]}, "payload": {"parts": ["video", "clips", "post"]}})
    ai = FakeAI({**ANSWER, "clips": [{"start": 0, "end": 30, "quote": "Welcome, church.", "caption": "Hi"}, *ANSWER["clips"][:2]]})
    assert da.work_once(drafts_client(app), lambda s: ai)
    system = ai.calls[0][0]
    assert "Tribe of Fire" in system and "Trabaphire" in system
    items = sorted(owner.get("/api/content").json(), key=lambda c: c["id"])
    assert len(items) == 3 and all(c["revisions"][0]["data"]["ai"]["brand_rev"] == 1 for c in items)
    assert any("opening" in n for n in items[0]["revisions"][0]["data"]["ai"]["notes"])


def test_tone_sliders_reach_the_prompt_only_when_moved():
    plain = brand.clean({"name": "RORE", "voice": ["warm"]})
    assert "Tone:" not in brand.prompt_block(plain)
    moved = brand.clean({"name": "RORE", "tone": {"casual": 4, "detail": 0, "energy": 2}})
    block = brand.prompt_block(moved)
    assert "Tone: very casual; very short, one or two sentences." in block
    assert brand.clean({"tone": {"casual": 99, "detail": "x", "energy": -3}}).tone.model_dump() == {"casual": 4, "detail": 2, "energy": 0}


def test_the_sample_post_shows_what_the_rules_do_without_an_ai(owner):
    d = start(owner, greeting="Peace be unto you", sign_off="Shalom, Tribe of Fire.", emoji="sparing",
              hashtags={"policy": "few", "tags": ["TribeOfFire", "RORE", "Faith", "Four"]}, tone={"casual": 3, "detail": 2, "energy": 2})
    s = owner.get("/api/brand").json()["sample"]
    assert s.startswith("Peace be unto you") and "Shalom, Tribe of Fire." in s
    assert "#TribeOfFire #RORE #Faith" in s and "#Four" not in s and "fairly casual" in s
    assert brand.sample_post(brand.clean({"hashtags": {"policy": "always", "tags": ["a", "b"]}}), "youtube").count("#") == 0
