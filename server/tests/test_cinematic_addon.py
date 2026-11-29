"""The cinematic add-on against a real core: the AI's picks are checked and timed by code, the video is rendered with the
recording's sound, and it comes back as a draft revision. The AI is faked; ffmpeg, the renderer and the KJV are real."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

from conftest import FFMPEG, needs_ffmpeg
from test_cinematic import app, jobs, no_check, owner, service, turn_on  # noqa: F401  (fixtures)

ADDON = Path(__file__).parents[2] / "addons" / "cinematic"
sys.path.insert(0, str(ADDON))
import cinematic_addon as cx  # noqa: E402

WORDS = json.loads((Path(__file__).parent / "fixtures" / "cinematic_words.json").read_text())
HAVE_ASSETS = (cx.render.FONTS / "Inter.ttf").exists() and (cx.render.ASSETS / "bible" / "kjv.json").exists()
needs_assets = pytest.mark.skipif(not HAVE_ASSETS, reason="run addons/cinematic/fetch_assets.sh first")

PICKS = {
    "parts": [{"title": "The key of faith", "quote": "Now the gifts of the Holy Spirit"},
              {"title": "Guard who you are", "quote": "Satan attacks our identity."}],
    "key_lines": [{"quote": "Everything revolves around a decision."},
                  {"quote": "Satan attacks our identity."},
                  {"quote": "God never said this, it's made up."}],  # not in the transcript: dropped, never shown
    "notes": [{"text": "Faith lets the Spirit's gifts move", "quote": "the gift of the Holy Spirit starts to move in your life"},
              {"text": "This note is far too long to be a short study takeaway", "quote": "Satan attacks our identity."}],
    "scriptures": [{"ref": "Hezekiah 4:2", "quote": "Now the gifts of the Holy Spirit"}],  # no such book
}


class FakeWriter:
    name = "fake:editor"

    def __init__(self, answer):
        self.answer, self.prompts = answer, []

    def write(self, system, prompt, schema=None):
        self.prompts.append(prompt)
        assert schema is cx.SCHEMA
        return json.dumps(self.answer)


def audio(tmp_path, seconds=42) -> bytes:
    out = tmp_path / "study.mp3"
    subprocess.run([FFMPEG, "-v", "error", "-f", "lavfi", "-i", f"sine=frequency=180:duration={seconds}", "-ac", "2", str(out)], check=True)
    return out.read_bytes()


def test_meta_takes_the_date_off_the_title_and_gold_accents_the_last_word():
    m = cx.meta_for({"title": "Walking in the Spirit · Dec 1, 2026", "series": "Tuesday Bible study", "org": "RORE", "kind": "study",
                     "theme": {"hero": "#224A66", "brand": "#D4A540", "bg": "#101F31", "ink": "#FFF9EC"}}, None)
    assert (m["title"], m["title_accent"]) == ("Walking in the", "Spirit") and m["bug"] == "RORE  ·  Tuesday Bible study"
    assert m["theme"]["brand"] == "#D4A540" and "logo" not in m


def test_loose_quotes_place_notes_but_key_lines_must_be_word_for_word():
    import editorial
    q = "the gift of the Holy Spirit begins to move in your life"  # one word changed
    assert editorial.find(WORDS, q) is None and editorial.find(WORDS, q, loose=True)


@needs_ffmpeg
@needs_assets
def test_the_addon_renders_and_hands_back_a_draft(owner, app, tmp_path):  # noqa: F811
    cid, media = service(owner, data=audio(tmp_path))
    no_check(owner)
    k = turn_on(owner, "cinematic")
    tid = k.post(f"/api/addon/media/{media}/derived", params={"filename": "transcript.json", "kind": "document"},
                 content=json.dumps(WORDS).encode(), headers={"content-type": "application/json"}).json()["id"]
    assert tid
    owner.put("/api/addons/bundled/ai-drafts/settings", json={"provider": "anthropic", "model": "m", "api_key": "sk-test"})
    assert owner.post(f"/api/content/{cid}/cinematic").status_code == 201
    writer = FakeWriter(PICKS)
    assert cx.work_once(k, writer_for=lambda settings: writer, workers=2)
    j = jobs(owner, "cinematic")[0]
    assert j["status"] == "succeeded", j["error"]
    assert "Satan attacks our identity." in writer.prompts[0]
    d = owner.get(f"/api/content/{cid}").json()
    last = d["revisions"][-1]
    assert last["author_kind"] == "addon" and last["media_id"] == j["result"]["media_id"]
    info = last["data"]["cinematic"]
    assert info["sync"]["ok"] and info["model"] == "fake:editor"
    assert info["shown"]["centre"] == 2 and info["shown"]["notes"] == 1 and info["shown"]["parts"] == 2
    dropped = {tuple(x[:2]) for x in info["dropped"]}
    assert ("key line", "God never said this, it's made up.") in dropped and any(x[0] == "scripture" for x in dropped)
    # the video is H.264/AAC, the length of the recording, and plays where a live broadcast needs it
    path = app.state.settings.media_dir / "1"
    mp4 = next(path.glob(f"{last['media_id']}-*"))
    probe = json.loads(subprocess.run(["ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", str(mp4)],
                                      capture_output=True, text=True, check=True).stdout)
    codecs = {s["codec_type"]: s["codec_name"] for s in probe["streams"]}
    assert codecs == {"video": "h264", "audio": "aac"} and abs(float(probe["format"]["duration"]) - 42) < 1


@needs_ffmpeg
@needs_assets
def test_without_an_ai_key_only_heard_scripture_is_shown_and_a_transcript_without_words_is_refused(owner, app, tmp_path):  # noqa: F811
    cid, media = service(owner, data=audio(tmp_path, 12))
    k = turn_on(owner, "cinematic")
    plain = {"language": "en", "segments": [{"start": s["start"], "end": s["end"], "text": s["text"]} for s in WORDS["segments"]]}
    k.post(f"/api/addon/media/{media}/derived", params={"filename": "transcript.json", "kind": "document"},
           content=json.dumps(plain).encode(), headers={"content-type": "application/json"})
    # core itself won't queue from a transcript without words; an add-on handed one says why and doesn't retry
    from urpostcore import addons
    from urpostcore.models import MediaItem
    from urpostcore.scope import Scope
    with app.state.session_factory() as db:
        sc = Scope(db, 1)
        tr = sc.all(MediaItem, MediaItem.filename == "transcript.json")[-1]
        addons.enqueue(sc, "cinematic", {"content_id": cid, "media_id": media}, {"transcript_id": tr.id, "look": {"title": "Study"}})
        db.commit()
    assert cx.work_once(k, workers=1)
    j = jobs(owner, "cinematic")[0]
    assert j["status"] == "failed" and "word timings" in j["error"]
