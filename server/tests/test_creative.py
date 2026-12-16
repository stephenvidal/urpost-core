from datetime import timedelta

from test_addons import upload
from test_cinematic import transcript
from test_postai import fake_ai, with_key
from test_series import channel
from urpostcore.models import now

LINES = [
    "There is a place here for you and the people you love.",
    "We see a welcome like this in the story of Luke 14.",
    "Who has taken a few minutes to make you feel at home?",
    "Sometimes an invitation looks like pulling up a spare chair at our table.",
    "This week find a way to share the welcome you have received.",
]


def source(c):
    m = upload(c)
    transcript(c, m["id"], [{"text": line, "start": i*6, "end": i*6+5.9} for i, line in enumerate(LINES)])
    item = c.post("/api/content", json={"kind": "broadcast", "media_id": m["id"], "title": "An invitation"}).json()
    url = "/api/creative/" + str(item["id"])
    response = c.get(url)
    assert response.status_code == 200, response.text
    return url, {"rev": 1, "fingerprint": response.json()["source"]["fingerprint"]}


def test_model_may_select_but_cannot_write_a_quote_or_spend_twice(app, owner):
    url, pin = source(owner)
    with_key(owner, monthly_cap=0)
    sent = []
    fake_ai(app, lambda *_: {"moments": [{"first": 0, "last": 1, "question": 2, "text": "invented quote"},
                                         {"first": 4, "last": 100, "question": 0}]}, sent)
    assert owner.post(url + "/suggest", json=pin).status_code == 409 and not sent
    with_key(owner, monthly_cap=1)
    moments = owner.post(url + "/suggest", json=pin).json()["moments"]
    assert moments == [{"first": 0, "last": 1, "question": 2}]
    assert owner.post(url + "/suggest", json=pin).json()["reused"] and len(sent) == 1
    data = {**pin, **moments[0], "kind": "quote", "from_suggestion": True}
    draft = owner.post(url + "/draft", json=data)
    assert draft.status_code == 201, draft.text
    assert owner.post(url + "/draft", json=data).json()["reused"]
    post = owner.get("/api/content/" + str(draft.json()["content_id"])).json()
    assert post["media_id"] and post["revisions"][0]["body"] == "“" + " ".join(LINES[:2]) + "”"
    assert not post["latest_approved_rev"]


def test_partial_week_needs_approval_and_a_fresh_source(owner):
    url, pin = source(owner)
    cid = channel(owner)
    owner.post(f"/api/channels/{cid}/check")
    def draft(kind):
        return owner.post(url + "/draft", json={**pin, "first": 0, "last": 1, "kind": kind}).json()["content_id"]
    article, clip, other = draft("article"), draft("clip"), draft("study")
    assert owner.post(f"/api/content/{clip}/revisions/1/approve").status_code == 409
    assert owner.post(f"/api/content/{article}/revisions/1/approve").status_code == 200
    row = {"id": article, "rev": 1, "channels": [cid], "at": (now()+timedelta(days=1)).isoformat()}
    assert owner.post(url + "/schedule", json={**pin, "selected": [row, {**row, "id": clip}]}).status_code == 409
    assert owner.get("/api/calendar").json() == []
    assert owner.post(url + "/schedule", json={**pin, "selected": [row]}).status_code == 200
    assert len(owner.get("/api/calendar").json()) == 1
    owner.post("/api/content/1/archive")
    assert owner.post(f"/api/content/{other}/revisions/1/approve").status_code == 409


def test_generated_time_is_stable_editable_and_requires_confirmation(owner):
    from datetime import datetime
    url, pin = source(owner)
    ch = channel(owner)
    owner.post(f"/api/channels/{ch}/check")
    ids = [owner.post(url + "/draft", json={**pin, "first": n, "last": n, "kind": "social"}).json()["content_id"]
           for n in (0, 1)]
    times = [owner.get(f"/api/content/{i}").json()["plan"]["at"] for i in ids]
    assert len(set(times)) == 2 and all(datetime.fromisoformat(t) > now() for t in times)
    assert [x["at"] for x in owner.get(url).json()["items"]] == times
    proposal = {"id": ids[0], "rev": 1, "at": times[0], "channels": [ch]}
    body = {**pin, "selected": [proposal]}
    assert owner.post(url + "/schedule", json=body).status_code == 409
    assert owner.post(f"/api/content/{ids[0]}/revisions/1/approve").status_code == 200
    assert owner.get("/api/calendar").json() == []
    proposal["at"] = (datetime.fromisoformat(times[0]) + timedelta(minutes=35)).isoformat()
    assert owner.post(url + "/schedule", json=body).status_code == 200
    assert owner.get("/api/calendar").json()[0]["scheduled_at"] == proposal["at"]


def test_teaching_range_and_rewrites(app, owner):
    url, pin = source(owner)
    assert owner.put(url + "/teaching", json={**pin, "version": 0, "first": 1, "last": 3}).status_code == 200
    with_key(owner, monthly_cap=1)
    sent = []
    fake_ai(app, lambda *_: {"options": ["A place for everyone."]}, sent)
    payload = {**pin, "first": 1, "last": 2, "mode": "reflection"}
    assert owner.post(url + "/rewrite", json=payload).json()["options"] == ["A place for everyone."]
    assert LINES[0] not in str(sent) and LINES[4] not in str(sent)
    draft = {**payload, "kind": "social", "wording": "Who could you welcome?"}
    assert owner.post(url + "/draft", json={**draft, "first": 0}).status_code == 409
    assert owner.post(url + "/draft", json={**draft, "mode": "exact"}).status_code == 422
    item = owner.post(url + "/draft", json=draft).json()["content_id"]
    row = owner.get(f"/api/content/{item}").json()
    assert row["revisions"][0]["body"].startswith("Who could you welcome?")
    assert not row["latest_approved_rev"]


def test_long_transcript_windows_have_overlap_and_cover_the_end():
    from urpostcore.creative import windows
    lines = [{"text": "word " * 60}] * 600
    parts = list(windows(lines, 3, 598))
    assert len(parts) > 3 and parts[0][0] == 3 and parts[-1][0]+len(parts[-1][1]) == 599
    assert all(a+len(chunk) > b for (a, chunk), (b, _) in zip(parts, parts[1:]))


def test_prepare_week_uses_different_moments_and_skips_declined(app, owner):
    url, pin = source(owner)
    with_key(owner)
    fake_ai(app, lambda *_: {"moments": [dict(first=i, last=i, question=1) for i in range(5)]})
    assert owner.post(url + "/suggest", json=pin).status_code == 200
    assert owner.post(url + "/dismiss", json={**pin, "first": 1, "reason": "Intro", "elapsed": 2}).status_code == 200
    plan = owner.get(url).json()["programs"]["balanced"]
    assert len({r["moment"]["first"] for r in plan}) >= 4
    assert all(r["moment"]["first"] != 1 for r in plan)
    proposal = plan[0]
    assert owner.post(url + "/draft", json={**pin, **proposal["moment"], "kind": proposal["kind"], "from_suggestion": True}).status_code == 201
    assert proposal not in owner.get(url).json()["programs"]["balanced"]
    assert owner.get("/api/calendar").json() == []


def test_outreach_skips_short_video_and_duplicate_formats():
    from urpostcore.creative import programs
    result = programs([dict(start=0, end=3, text="Welcome")], [dict(first=0, last=0)], [], [], True)
    assert [r["kind"] for r in result["outreach"]] == ["social", "quote", "thumbnail"]


def test_ministry_preferences_are_explicit_and_separated(app, owner):
    url, pin = source(owner)
    with_key(owner)
    calls = []
    fake_ai(app, lambda *_: {"options": ["A warm welcome."]}, calls)
    payload = {**pin, "first": 1, "last": 2, "mode": "reflection"}
    assert owner.post(url + "/rewrite", json=payload).status_code == 200
    changes = {"service_mix": "outreach", "writing_direction": "Gentle tone", "retired_words": "Old program",
               "design_direction": "Art deco"}
    assert owner.put("/api/church", json=changes).status_code == 200
    assert owner.get(url).json()["default_mix"] == "outreach"
    assert owner.post(url + "/rewrite", json=payload).status_code == 200
    assert len(calls) == 2 and "Gentle tone" not in str(calls[0])
    assert "Gentle tone" in str(calls[1]) and "Old program" in str(calls[1]) and "Art deco" not in str(calls[1])
    assert owner.put("/api/church", json={"service_mix": "other"}).status_code == 422
    assert owner.put("/api/church", json={"writing_direction": ""}).json()["writing_direction"] == ""


def test_legacy_prefix_requires_original_version_and_transcript():
    from urpostcore.creative import matches
    info = {"fingerprint": "new", "legacy_fingerprint": "old", "transcript_id": 1}
    original = {"fingerprint": "old", "truncated": True, "transcript_id": 1}
    assert matches(original, info)
    assert not matches(dict(original, truncated=False), info)
    assert not matches(original, dict(info, transcript_id=2))
    assert not matches(original, dict(info, legacy_fingerprint="edited"))
