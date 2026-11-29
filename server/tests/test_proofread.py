"""The transcript check before a cinematic version: the AI's suggestions are kept only when the words are really there,
the speech tool's own doubts are added, a person decides each place, saving corrects the transcript and its captions
without losing the word times, remembered fixes go into the brand voice draft (an Admin approves it), and the next
transcripts are corrected by themselves."""

from __future__ import annotations

import copy
import json
import sys
from pathlib import Path

from test_addons import addon_client, make_token
from test_cinematic import app, jobs, owner, service, transcript, turn_on  # noqa: F401  (fixtures)
from urpostcore import proofread, transcript_fix

ADDONS = Path(__file__).parents[2] / "addons"
sys.path.insert(0, str(ADDONS / "transcripts"))
sys.path.insert(0, str(ADDONS / "cinematic"))
import transcripts_addon as ta  # noqa: E402


def w(start, end, word, p=0.95):
    return {"start": start, "end": end, "word": word, "p": p}


SEGS = [
    {"start": 0.0, "end": 4.0, "text": "Welcome to Trabaphire, family.",
     "words": [w(0.0, 0.5, "Welcome"), w(0.5, 0.7, "to"), w(0.8, 2.0, "Trabaphire,", 0.31), w(2.1, 2.6, "family.")]},
    {"start": 4.0, "end": 9.0, "text": "Turn with me to Habakuk two and verse four.",
     "words": [w(4.0, 4.2, "Turn"), w(4.2, 4.4, "with"), w(4.4, 4.5, "me"), w(4.5, 4.6, "to"), w(4.7, 5.4, "Habakuk", 0.4),
               w(5.5, 5.8, "two"), w(5.8, 6.0, "and"), w(6.0, 6.4, "verse"), w(6.4, 6.9, "four.")]},
    {"start": 9.0, "end": 13.0, "text": "The just shall live by his fecund faith.",
     "words": [w(9.0, 9.2, "The"), w(9.2, 9.5, "just"), w(9.5, 9.8, "shall"), w(9.8, 10.1, "live"), w(10.1, 10.3, "by"),
               w(10.3, 10.6, "his"), w(10.6, 11.2, "fecund", 0.2), w(11.2, 11.9, "faith.")]},
    {"start": 13.0, "end": 16.0, "text": "Trabaphire is a family.",
     "words": [w(13.0, 13.9, "Trabaphire", 0.5), w(14.0, 14.2, "is"), w(14.2, 14.3, "a"), w(14.3, 15.0, "family.")]},
]

AI = [
    {"line": 0, "heard": "Trabaphire", "suggest": "Tribe of Fire", "kind": "name", "why": "the church's name"},
    {"line": 1, "heard": "Habakuk", "suggest": "Habakkuk", "kind": "scripture", "why": "book of the Bible"},
    {"line": 2, "heard": "the Lord is my shepherd", "suggest": "x", "kind": "word", "why": "not in this line"},  # invented: dropped
    {"line": 99, "heard": "family", "suggest": "Family", "kind": "word", "why": "no such line"},  # dropped
]


# ---- Changing words without losing their timing ---------------------------------------------------------------
def test_a_fix_keeps_the_time_and_punctuation_of_the_words_it_replaces():
    seg = copy.deepcopy(SEGS[0])
    assert transcript_fix.apply(seg, "Trabaphire", "Tribe of Fire") == 1
    assert seg["text"] == "Welcome to Tribe of Fire, family."
    new = [x for x in seg["words"] if x.get("fixed")]
    assert [x["word"] for x in new] == ["Tribe", "of", "Fire,"]
    assert new[0]["start"] == 0.8 and new[-1]["end"] == 2.0 and all(a["end"] <= b["start"] + 1e-9 for a, b in zip(new, new[1:]))
    assert seg["words"][-1]["word"] == "family."


def test_the_dictionary_fixes_every_place_and_the_addon_copy_agrees_with_core():
    a, b = {"segments": copy.deepcopy(SEGS)}, {"segments": copy.deepcopy(SEGS)}
    fixes = {"Trabaphire": "Tribe of Fire", "habakuk": "Habakkuk"}
    assert transcript_fix.apply_dictionary(a, fixes) == ta.apply_dictionary(b, fixes)
    assert a == b
    assert a["segments"][3]["text"] == "Tribe of Fire is a family." and "Habakkuk two" in a["segments"][1]["text"]


# ---- Building the list ------------------------------------------------------------------------------------------
def test_only_suggestions_found_in_their_line_are_kept_and_the_speech_tools_doubts_are_added():
    items = proofread.build_items({"segments": SEGS}, AI, {"fixes": {}, "names": []})
    heard = [(i["heard"], i["source"]) for i in items]
    assert ("Trabaphire", "ai") in heard and ("Habakuk", "ai") in heard
    assert not any("shepherd" in h for h, _ in heard) and not any(i["seg"] == 99 for i in items)
    assert ("fecund", "speech") in heard  # p 0.2, a real word that doesn't fit: listen again
    assert not any(h == "Trabaphire" and s == "speech" and i["seg"] == 0 for (h, s), i in zip(heard, items))  # not listed twice
    assert [i["start"] for i in items] == sorted(i["start"] for i in items)
    first = next(i for i in items if i["heard"] == "Trabaphire" and i["seg"] == 0)
    assert first["remember"] and first["start"] == 0.8 and first["end"] == 2.0


def test_the_churchs_own_spelling_is_never_flagged():
    items = proofread.build_items({"segments": [{"start": 0, "end": 2, "text": "Tribe of Fire rises."}]},
                                  [{"line": 0, "heard": "Tribe of Fire", "suggest": "", "kind": "name", "why": ""}],
                                  {"fixes": {"Trabaphire": "Tribe of Fire"}, "names": []})
    assert items == []


# ---- The whole way, through core -------------------------------------------------------------------------------
class Writer:
    name = "fake:proofreader"

    def __init__(self, items):
        self.items, self.prompts = items, []

    def write(self, system, prompt, schema=None):
        self.prompts.append(prompt)
        return json.dumps({"items": self.items})


def _file(app, mid):
    from urpostcore.models import MediaItem
    from urpostcore.storage import media_path
    with app.state.session_factory() as db:
        return media_path(app.state.settings.media_dir, db.get(MediaItem, mid)).read_text()


def _captions(owner, media):
    k = addon_client(owner.app, make_token(owner, scopes=["media.attach"], kinds=(), name="Captions by hand")["token"])
    return k.post(f"/api/addon/media/{media}/derived", params={"filename": "captions.vtt", "kind": "document"},
                  content=ta.to_vtt(SEGS).encode(), headers={"content-type": "text/vtt"}).json()["id"]


def test_the_check_comes_first_then_a_persons_decisions_correct_the_transcript_and_the_video_follows(owner, app):  # noqa: F811
    import cinematic_addon as cx

    cid, media = service(owner)
    tid = transcript(owner, media, SEGS)
    vtt = _captions(owner, media)
    k = turn_on(owner, "cinematic")
    owner.put("/api/addons/bundled/ai-drafts/settings", json={"provider": "anthropic", "model": "m", "api_key": "sk-test"})
    st = owner.post(f"/api/content/{cid}/cinematic").json()
    assert st["proofread_job"]["status"] == "queued" and st["job"] is None and not jobs(owner, "cinematic")
    writer = Writer(AI)
    assert cx.work_once(k, writer_for=lambda s: writer)
    assert "[0] Welcome to Trabaphire, family." in writer.prompts[0] and "unsure of: Trabaphire," in writer.prompts[0]
    st = owner.get(f"/api/content/{cid}/cinematic").json()
    rv = st["review"]
    assert rv["status"] == "open" and rv["model"] == "fake:proofreader" and not jobs(owner, "cinematic")
    assert owner.post(f"/api/content/{cid}/cinematic").status_code == 409  # a person decides first
    by = {i["heard"]: i for i in rv["items"] if i["seg"] in (0, 1, 2)}
    assert by["Trabaphire"]["line"] == "Welcome to Trabaphire, family."
    decisions = [{"id": by["Trabaphire"]["id"], "action": "accept", "remember": True},
                 {"id": by["Habakuk"]["id"], "action": "accept", "text": "Habakkuk chapter"},
                 {"id": by["fecund"]["id"], "action": "accept", "text": ""}]  # nothing typed: kept as heard
    r = owner.put(f"/api/reviews/{rv['id']}", json={"decisions": decisions})
    assert r.status_code == 200, r.text
    res = r.json()["review"]["result"]
    assert res["applied"] == 2 and res["also"] == 1 and res["taught"]["added"] == ["Trabaphire"]
    doc = json.loads(_file(app, tid))
    texts = [s["text"] for s in doc["segments"]]
    assert texts[0] == "Welcome to Tribe of Fire, family." and texts[3] == "Tribe of Fire is a family."  # remembered: everywhere
    assert "Habakkuk chapter two" in texts[1] and "fecund" in texts[2]
    assert doc["reviewed"]["review_id"] == rv["id"] and doc["segments"][0]["words"][2]["start"] == 0.8
    assert "Tribe of Fire, family." in _file(app, vtt)  # the captions say it too
    # the brand voice learned it, as a draft an Admin approves
    draft = owner.get("/api/brand").json()["draft"]
    assert {"heard": "Trabaphire", "correct": "Tribe of Fire"} in draft["data"]["misheard"]
    # and the video was queued with the corrected transcript
    j = jobs(owner, "cinematic")[0]
    assert j["payload"]["transcript_id"] == tid and j["status"] == "queued"
    assert owner.put(f"/api/reviews/{rv['id']}", json={"decisions": []}).status_code == 409  # saved once


def test_with_nothing_to_check_the_video_goes_straight_on(owner):  # noqa: F811
    import cinematic_addon as cx

    cid, media = service(owner)
    transcript(owner, media, [{**s, "words": [{**x, "p": 0.99} for x in s["words"]]} for s in SEGS])
    k = turn_on(owner, "cinematic")
    owner.post(f"/api/content/{cid}/cinematic")
    assert cx.work_once(k)  # no AI key: only the speech tool's doubts, and it had none
    st = owner.get(f"/api/content/{cid}/cinematic").json()
    assert st["review"]["status"] == "clean" and st["job"]["status"] == "queued"


def test_the_check_can_be_switched_off_and_asked_for_by_itself_from_the_library(owner):  # noqa: F811
    cid, media = service(owner)
    transcript(owner, media, SEGS)
    turn_on(owner, "cinematic")
    assert owner.get(f"/api/library/{media}/review").json()["review"] is None
    st = owner.post(f"/api/library/{media}/review").json()
    assert st["job"]["status"] == "queued" and st["job"]["kind"] == "proofread"
    owner.put("/api/cinematic/settings", json={"check_transcript": False})
    st = owner.post(f"/api/content/{cid}/cinematic").json()
    assert st["job"]["kind"] == "cinematic"


def test_new_transcripts_use_the_approved_dictionary_and_listen_for_the_names(owner, app):  # noqa: F811
    st = owner.post("/api/brand/draft").json()
    data = {**st["draft"]["data"], "misheard": [{"heard": "Trabaphire", "correct": "Tribe of Fire"}],
            "speakers": [{"name": "Marlon Curtis", "title": "Bishop"}]}
    edits = owner.patch("/api/brand/draft", json={"data": data, "expected_edits": st["draft"]["edits"]}).json()["draft"]["edits"]
    worker = turn_on(owner, "transcripts")
    assert worker.get("/api/addon/dictionary").json()["fixes"] == []  # a draft isn't used until it is approved
    owner.post("/api/brand/draft/approve", json={"rev": st["draft"]["rev"], "edits": edits})
    d = worker.get("/api/addon/dictionary").json()
    assert d["fixes"] == [{"heard": "Trabaphire", "correct": "Tribe of Fire"}] and "Bishop Marlon Curtis" in d["names"]

    class Engine:
        hotwords = ""

        def transcribe(self, path, on_segment):
            self.heard_with = self.hotwords
            return "en", copy.deepcopy(SEGS)

    _, media = service(owner)
    owner.post("/api/jobs", json={"kind": "transcribe", "subject": {"media_id": media}})
    eng = Engine()
    orig = ta._audio_only
    ta._audio_only = lambda src, on_progress=None: src  # the fake recording isn't real audio
    try:
        assert ta.work_once(worker, eng)
    finally:
        ta._audio_only = orig
    assert "Tribe of Fire" in eng.heard_with and "Bishop Marlon Curtis" in eng.heard_with
    j = jobs(owner, "transcribe")[-1]
    assert j["status"] == "succeeded", j["error"]
    doc = json.loads(_file(app, j["result"]["transcript_media_id"]))
    assert doc["segments"][0]["text"] == "Welcome to Tribe of Fire, family." and doc["fixes"][0]["count"] == 2
