"""How the cinematic version looks (Nov 30, 2026, from a viewer of the first full study): the recording's own intro
plays as it is (found in each recording, never a saved copy), the title comes up when the teacher says it, and quiet
stretches show the lesson title instead of repeating the schedule name. Real ffmpeg and renderer; the AI is a dict."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

from conftest import FFMPEG, needs_ffmpeg
from test_cinematic import app, jobs, owner, service, transcript  # noqa: F401  (fixtures)

ADDON = Path(__file__).parents[2] / "addons" / "cinematic"
sys.path.insert(0, str(ADDON))
sys.path.insert(0, str(ADDON / "engine"))
import cinematic_addon as cx  # noqa: E402
import editorial  # noqa: E402
import intro  # noqa: E402
from cinematic_addon import pipeline  # noqa: E402

WORDS = json.loads((Path(__file__).parent / "fixtures" / "cinematic_words.json").read_text())
HAVE_ASSETS = (cx.render.FONTS / "Inter.ttf").exists() and (cx.render.ASSETS / "bible" / "kjv.json").exists()
needs_assets = pytest.mark.skipif(not HAVE_ASSETS, reason="run addons/cinematic/fetch_assets.sh first")
TITLE = "The Understanding of a True Believer"   # said at 24 s in the fixture: "This is the understanding of a true believer."
PICKS = {"parts": [], "notes": [{"text": "Faith lets the Spirit's gifts move", "quote": "the gift of the Holy Spirit starts to move in your life"}],
         "key_lines": [{"quote": "Everything revolves around a decision."}], "scriptures": [],
         "lesson": {"title": TITLE, "subtitle": "", "quote": "This is the understanding of a true believer."}, "model": "fake"}


def recording(tmp_path, intro_s=6, total=45) -> Path:
    """A moving intro (a test pattern), then a still slide for the rest, with sound: a faceless study's shape."""
    out = tmp_path / "rec.mp4"
    subprocess.run([FFMPEG, "-y", "-v", "error", "-f", "lavfi", "-i", f"testsrc2=size=640x360:rate=30:duration={intro_s}",
                    "-f", "lavfi", "-i", f"color=c=0x203040:size=640x360:rate=30:duration={total - intro_s}",
                    "-f", "lavfi", "-i", f"sine=frequency=200:duration={total}", "-filter_complex", "[0:v][1:v]concat=n=2:v=1[v]",
                    "-map", "[v]", "-map", "2:a", "-c:v", "libx264", "-preset", "ultrafast", "-c:a", "aac", "-shortest", str(out)], check=True)
    return out


def run(tmp_path, rec, screen=None, picks=PICKS, title=TITLE):
    (tmp_path / "tr.json").write_text(json.dumps(WORDS))
    meta = cx.meta_for({"title": title, "series": "Tuesday Bible study", "org": "RORE", "kind": "study", "screen": screen or {}}, None)
    if picks:
        meta["editorial"] = dict(picks)
    man = pipeline.run(rec, tmp_path / "out", meta, tmp_path / "tr.json", workers=2, require_words=True)
    return man, json.loads((tmp_path / "out" / "plan.json").read_text())


def frame_at(path: Path, t: float) -> np.ndarray:
    raw = subprocess.run([FFMPEG, "-v", "error", "-ss", str(t), "-i", str(path), "-frames:v", "1", "-vf", "scale=64:36", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
                         capture_output=True, check=True).stdout
    return np.frombuffer(raw, np.uint8).reshape(36, 64, 3).astype(int)


# ---- finding the intro ------------------------------------------------------------------------------------------------
def test_the_intro_ends_where_the_picture_first_stays_still():
    moving = np.random.default_rng(1).uniform(0, 255, (40, intro.SH, intro.SW)).astype(np.float32)   # 10 s of change
    still = np.full((80, intro.SH, intro.SW), 40, np.float32)                                          # 20 s of a slide
    assert intro.find_end(np.concatenate([moving, still])) == pytest.approx(40 / intro.FPS_SCAN, abs=0.3)
    assert intro.find_end(still) is None                    # still from the start: there is no intro
    assert intro.find_end(moving) is None                   # never settles: not a faceless study, leave it alone
    short = np.concatenate([moving[:20], still[:30], moving[:20], still])   # a 7.5 s pause inside the intro is not its end
    assert intro.find_end(short) == pytest.approx(70 / intro.FPS_SCAN, abs=0.3)


@needs_ffmpeg
def test_a_real_recording_is_measured_each_time_and_a_sound_file_has_no_intro(tmp_path):
    assert intro.detect(recording(tmp_path, intro_s=6, total=30))["end"] == pytest.approx(6.0, abs=0.3)
    snd = tmp_path / "s.mp3"
    subprocess.run([FFMPEG, "-y", "-v", "error", "-f", "lavfi", "-i", "sine=duration=5", str(snd)], check=True)
    assert intro.detect(snd)["end"] == 0
    assert intro.detect(snd, "none")["end"] == 0
    assert intro.detect(tmp_path / "rec.mp4", "fixed", 4.5)["end"] == 4.5


# ---- finding the title -------------------------------------------------------------------------------------------------
def test_the_title_is_found_where_it_is_said_word_for_word_or_nearly():
    exact = editorial.find_title(WORDS, TITLE)
    assert exact and 24 < exact[0] < 26 and len(exact[2]) == 6
    near = editorial.find_title(WORDS, "Understanding of the True Believer")   # one word heard differently
    assert near and abs(near[0] - exact[0]) < 1.5
    assert editorial.find_title(WORDS, "Faith") is None                         # one word could be heard anywhere
    assert editorial.find_title(WORDS, TITLE, after=30) is None                 # only after the intro


def test_an_ai_title_is_used_only_if_the_teacher_really_says_it():
    made_up = {"lesson": {"title": "Seven Keys to Victory", "subtitle": "", "quote": "This is the understanding of a true believer."}}
    got = editorial.lesson(WORDS, made_up, TITLE)
    assert got["title"] == TITLE and got["at"]                                  # falls back to the service's own title, found
    said = editorial.lesson(WORDS, {"lesson": {"title": "Understanding of a true believer", "subtitle": "Never said at all",
                                               "quote": "This is the understanding of a true believer."}}, "Tuesday study")
    assert said["title"] == "Understanding of a true believer" and said["subtitle"] == "" and said["at"]
    assert editorial.lesson(WORDS, {}, "Walking in the Spirit")["at"] is None  # not said: shown after the intro instead


# ---- the whole video ---------------------------------------------------------------------------------------------------
@needs_ffmpeg
@needs_assets
def test_the_intro_plays_as_recorded_and_the_title_comes_up_when_it_is_said(tmp_path):
    rec = recording(tmp_path)
    man, plan = run(tmp_path, rec)
    assert man["intro"]["end"] == pytest.approx(6.0, abs=0.3) and plan["start"] == man["intro"]["end"]
    out = tmp_path / "out" / "cinematic.mp4"
    probe = json.loads(subprocess.run(["ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", str(out)],
                                      capture_output=True, text=True, check=True).stdout)
    v = next(s for s in probe["streams"] if s["codec_type"] == "video")
    assert (v["codec_name"], v["width"], v["height"], int(v["nb_frames"])) == ("h264", 1280, 720, 45 * 30)
    # the first seconds are the recording's own picture; after the intro, the drawn one
    assert np.abs(frame_at(out, 2.0) - frame_at(rec, 2.0)).mean() < 12
    assert np.abs(frame_at(out, 20.0) - frame_at(rec, 20.0)).mean() > 8
    # the title: at the moment it is said, its words landing with his, not before he speaks
    assert plan["opening_title"] is False and 24 < plan["title_card"]["t"] < 26 and len(plan["title_card"]["word_t"]) == 6
    assert man["title"] == {"text": TITLE, "said_at": plan["title_card"]["t"], "source": "said", "after_intro": False}
    assert man["sync"]["ok"]
    # quiet stretches show the lesson title, not the schedule name that already sits at the top
    assert plan["centre_label"] == "title" and plan["emblem"] == TITLE


@needs_ffmpeg
@needs_assets
def test_the_settings_bring_back_the_title_after_the_intro_and_the_old_centre(tmp_path):
    man, plan = run(tmp_path, recording(tmp_path), screen={"title_after_intro": True, "centre_label": "series", "intro": "none"})
    assert plan["start"] == 0 and man["intro"]["how"] == "Turned off in the settings"
    assert plan["opening_title"] is True and plan["title_card"]
    assert plan["emblem"] != TITLE


@needs_ffmpeg
@needs_assets
def test_a_title_never_said_opens_the_video_and_nothing_is_drawn_over_the_intro(tmp_path):
    early = dict(PICKS, notes=[{"text": "Too early", "quote": "Now the gifts of the Holy Spirit"}], lesson={"title": "", "subtitle": "", "quote": ""})
    man, plan = run(tmp_path, recording(tmp_path, intro_s=18), picks=early, title="Walking in the Spirit")
    assert plan["opening_title"] is True and "title_card" not in plan and man["title"]["said_at"] is None
    assert ["note", "Too early", "said during the recording's intro"] in [list(d) for d in man["dropped"]]


# ---- the settings ------------------------------------------------------------------------------------------------------
def test_the_look_settings_default_to_the_viewer_feedback_and_reach_the_job(owner, app):  # noqa: F811
    s = owner.get("/api/cinematic/settings").json()
    assert (s["intro"], s["intro_s"], s["title_after_intro"], s["centre_label"]) == ("auto", None, False, "title")
    assert owner.put("/api/cinematic/settings", json={"intro": "fixed"}).status_code == 422          # needs its length
    assert owner.put("/api/cinematic/settings", json={"centre_label": "logo"}).status_code == 422
    s = owner.put("/api/cinematic/settings", json={"intro": "fixed", "intro_s": 87, "title_after_intro": True, "centre_label": "series"}).json()
    assert (s["intro"], s["intro_s"], s["title_after_intro"], s["centre_label"]) == ("fixed", 87.0, True, "series")
    assert s["check_transcript"] is True                                                                  # other switches untouched
    from urpostcore import cinematic
    from urpostcore.models import ContentItem
    from urpostcore.scope import Scope
    cid, _ = service(owner)
    with app.state.session_factory() as db:
        look = cinematic.look(Scope(db, 1), db.get(ContentItem, cid))
    assert look["screen"] == {"intro": "fixed", "intro_s": 87.0, "title_after_intro": True, "centre_label": "series"}
    m = cx.meta_for(look, None)
    assert (m["intro_mode"], m["intro_s"], m["title_after_intro"], m["centre_label"]) == ("fixed", 87.0, True, "series")
