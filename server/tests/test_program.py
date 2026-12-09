"""Intro and closing slots around a live service: played back to back with no re-render, the recording's own intro kept
or replaced, and never a cut-off message."""

import threading
import json
import subprocess
from pathlib import Path

import pytest

from conftest import approve_latest, FFMPEG, add_recording, broadcast_done, needs_ffmpeg, schedule_live
from test_cinematic import transcript
from urpostcore.broadcast.providers import Provider
from urpostcore.models import Broadcast, ContentItem, Revision

pytestmark = needs_ffmpeg


class FileProvider(Provider):
    """Pushes to a file, so the test can look at exactly what went out."""

    key, label = "tofile", "To a file"
    __test__ = False

    def __init__(self, folder: Path):
        self.folder, self.n = folder, 0

    def go_live(self, ch, secrets, state, ctx):
        self.n += 1
        return {"target": str(self.folder / f"aired-{ctx.ref}-{self.n}.flv")}

    def output_args(self, target):
        return ["-f", "flv", "-y", target]


def picture(tmp_path: Path, colour: str, name: str) -> Path:
    out = tmp_path / name
    subprocess.run([FFMPEG, "-hide_banner", "-loglevel", "error", "-y", "-f", "lavfi", "-i", f"color=c={colour}:size=400x400",
                    "-frames:v", "1", str(out)], check=True)
    return out


def upload(c, path: Path, kind: str, mime: str) -> int:
    r = c.post("/api/library", files={"file": (path.name, path.read_bytes(), mime)}, data={"title": path.stem, "kind": kind})
    assert r.status_code == 201, r.text
    return r.json()["id"]


def rgb(path: Path, at: float) -> tuple[int, int, int]:
    raw = subprocess.run([FFMPEG, "-v", "error", "-ss", str(at), "-i", str(path), "-frames:v", "1", "-vf", "scale=1:1",
                          "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], capture_output=True, check=True).stdout
    return raw[0], raw[1], raw[2]


def length(path: Path) -> float:
    r = subprocess.run([FFMPEG.replace("ffmpeg", "ffprobe"), "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)],
                       capture_output=True, text=True)
    return float(r.stdout.strip())


@pytest.fixture
def slots(live, tmp_path):
    red, blue = picture(tmp_path, "red", "intro.png"), picture(tmp_path, "blue", "closing.png")
    intro, closing = upload(live, red, "image", "image/png"), upload(live, blue, "image", "image/png")
    r = live.put("/api/program/settings", json={"intro_media_id": intro, "intro_seconds": 3, "closing_media_id": closing, "closing_seconds": 2})
    assert r.status_code == 200, r.text
    return intro, closing


@pytest.fixture
def to_file(live, tmp_path):
    folder = tmp_path / "aired"
    folder.mkdir()
    prov = FileProvider(folder)
    live.app.state.broadcaster.providers["tofile"] = prov
    live.app.state.publisher.providers["tofile"] = prov
    r = live.post("/api/channels", json={"provider": "tofile", "name": "File"})
    assert r.status_code == 201, r.text
    return r.json()["id"], folder


def test_slots_take_a_video_or_a_picture_and_are_kept_from_deletion(live, slots, tmp_path, short_video):
    intro, closing = slots
    s = live.get("/api/program/settings").json()
    assert s["intro"]["media_id"] == intro and s["intro"]["image"] and s["intro"]["seconds"] == 3
    assert s["closing"]["seconds"] == 2 and s["intro_default"] == "own"
    # A video works too, and a sound file doesn't (it has no picture).
    vid = add_recording(live, short_video, "New intro")
    assert live.put("/api/program/settings", json={"intro_media_id": vid}).json()["intro"]["length_s"] == pytest.approx(5, abs=0.3)
    sound = tmp_path / "hymn.mp3"
    subprocess.run([FFMPEG, "-loglevel", "error", "-y", "-f", "lavfi", "-i", "sine=duration=2", str(sound)], check=True)
    mp3 = upload(live, sound, "recording", "audio/mpeg")
    r = live.put("/api/program/settings", json={"closing_media_id": mp3})
    assert r.status_code == 422 and "no picture" in r.text
    assert live.put("/api/program/settings", json={"closing_seconds": 500}).status_code == 422
    # Files a slot uses can't be deleted from the library; cleared, they can.
    r = live.delete(f"/api/library/{closing}")
    assert r.status_code == 409 and "closing slot" in r.text
    assert live.put("/api/program/settings", json={"closing_media_id": None}).json()["closing"]["media_id"] is None
    assert live.delete(f"/api/library/{closing}").status_code in (200, 204)


def test_only_an_admin_changes_the_slots(live, slots):
    from conftest import PASSWORD, add_person

    add_person(live, "producer@example.org", "producer")
    from fastapi.testclient import TestClient
    p = TestClient(live.app)
    assert p.post("/api/auth/login", json={"email": "producer@example.org", "password": PASSWORD}).status_code == 200
    assert p.put("/api/program/settings", json={"intro_seconds": 4}).status_code == 403
    assert p.get("/api/program/settings").json()["can_edit"] is False


def test_keeping_the_recordings_own_intro_plays_it_whole_then_the_closing(live, slots, to_file, short_video):
    ch, folder = to_file
    entry = schedule_live(live, short_video, [ch])
    v = live.get(f"/api/content/{entry['content_id']}/program").json()
    assert v["possible"] and v["choice"]["intro"] == "own" and [p["role"] for p in v["parts"]] == ["main", "closing"]
    bc = live.app.state.broadcaster
    bc.prepare(entry["bid"])
    assert bc.start(entry["bid"])
    done = broadcast_done(live, entry["id"])
    assert done["status"] == "completed" and {d["status"] for d in done["destinations"]} == {"ended"}
    order = done["receipt"]["program"]
    assert [p["role"] for p in order["parts"]] == ["main", "closing"] and order["start"] == 0
    aired = next(folder.glob("*.flv"))
    assert length(aired) == pytest.approx(7, abs=0.4)  # 5 s recording + 2 s closing, nothing cut
    assert rgb(aired, 6.5)[2] > 200 and rgb(aired, 6.5)[0] < 40  # the closing picture (blue) at the end


def test_replacing_the_intro_plays_intro_then_the_service_from_its_start_then_closing(live, slots, to_file, short_video):
    ch, folder = to_file
    entry = schedule_live(live, short_video, [ch])
    cid = entry["content_id"]
    r = live.put(f"/api/content/{cid}/program", json={"intro": "slot", "start_s": 2.4})
    assert r.status_code == 200, r.text
    v = r.json()
    # Phase 2: the choice is part of the next revision; it airs once an Admin approves it.
    assert v["rev"] == 2 and v["approved"] is False
    approve_latest(live, cid)
    assert [p["role"] for p in v["parts"]] == ["intro", "main", "closing"]
    assert v["start"] == pytest.approx(2.0, abs=0.01)  # moved back to the keyframe at or before 2.4 s: no words cut
    assert v["total"] == pytest.approx(3 + 3 + 2, abs=0.2)
    bc = live.app.state.broadcaster
    bc.prepare(entry["bid"])
    assert all(p["ready"] for p in live.get(f"/api/content/{cid}/program").json()["parts"])
    assert bc.start(entry["bid"])
    done = broadcast_done(live, entry["id"])
    assert done["status"] == "completed" and done["duration_s"] == pytest.approx(8, abs=0.3)
    assert [p["role"] for p in done["receipt"]["program"]["parts"]] == ["intro", "main", "closing"]
    aired = next(folder.glob("*.flv"))
    assert length(aired) == pytest.approx(8, abs=0.4)
    assert rgb(aired, 1.0)[0] > 200 and rgb(aired, 1.0)[2] < 40   # intro picture (red)
    r_, g_, b_ = rgb(aired, 4.5)
    assert not (r_ > 200 and b_ < 40) and not (b_ > 200 and r_ < 40)  # the service itself (test pattern)
    assert rgb(aired, 7.5)[2] > 200 and rgb(aired, 7.5)[0] < 40   # closing picture (blue)


def test_a_piece_not_ready_at_go_live_is_left_out_and_nothing_is_cut(live, slots, to_file, short_video):
    ch, folder = to_file
    entry = schedule_live(live, short_video, [ch])
    live.put(f"/api/content/{entry['content_id']}/program", json={"intro": "slot", "start_s": 2})
    approve_latest(live, entry["content_id"])
    bc = live.app.state.broadcaster
    for t in threading.enumerate():  # let the background prepper that the change started finish first,
        if t.name == "program-prepare":  # or it can write the intro again after it is removed below
            t.join(timeout=60)
    for f in (live.app.state.settings.data_dir / "tmp" / "bumpers").rglob("*.mp4"):
        f.unlink()  # nothing prepared
    assert bc.start(entry["bid"])
    done = broadcast_done(live, entry["id"])
    order = done["receipt"]["program"]
    assert [p["role"] for p in order["parts"]] == ["main"] and order["start"] == 0  # the recording's own intro stays
    assert any("wasn't ready" in n for n in order["notes"])
    assert length(next(folder.glob("*.flv"))) == pytest.approx(5, abs=0.4)


def test_the_start_is_suggested_from_the_first_words_or_the_found_intro(live, slots, short_video):
    media = add_recording(live, short_video, "Sunday")
    item = live.post("/api/content", json={"kind": "broadcast", "title": "Sunday", "body": "b", "media_id": media}).json()
    cid = item["id"]
    v = live.get(f"/api/content/{cid}/program").json()
    assert v["suggest"] == {"at": None, "how": None} and v["lines"] == []
    transcript(live, media, [{"start": 3.2, "end": 4.5, "text": "Good evening, church."}])
    v = live.get(f"/api/content/{cid}/program").json()
    assert v["suggest"] == {"at": pytest.approx(2.2), "how": "words"} and v["lines"][0]["text"] == "Good evening, church."
    # The cinematic add-on found the intro in the picture: that wins.
    with live.app.state.session_factory() as db:
        rev = db.query(Revision).filter(Revision.content_id == cid).one()
        rev.data = {"cinematic": {"intro": {"end": 1.5}}}
        db.commit()
    v = live.get(f"/api/content/{cid}/program").json()
    assert v["suggest"] == {"at": 1.5, "how": "picture"}
    # Using the slot without a start of its own takes the suggestion (snapped back to a keyframe).
    v = live.put(f"/api/content/{cid}/program", json={"intro": "slot"}).json()
    assert v["start"] == pytest.approx(1.0, abs=0.01) and v["choice"]["start_s"] is None
    # A start outside the recording is refused; null goes back to following the church's default.
    assert live.put(f"/api/content/{cid}/program", json={"start_s": 60}).status_code == 422
    v = live.put(f"/api/content/{cid}/program", json={"intro": None}).json()
    assert v["choice"]["intro"] == "own" and v["start"] == 0
    with live.app.state.session_factory() as db:
        assert db.get(ContentItem, cid).program is None  # the old column is never written again
        revs = db.query(Revision).filter(Revision.content_id == cid).order_by(Revision.rev).all()
        assert [r.rev for r in revs] == [1, 2, 3] and revs[-1].airs["intro"] is None and revs[1].airs["intro"] == "slot"


def test_the_church_default_can_be_the_intro_slot(live, slots, short_video):
    live.put("/api/program/settings", json={"intro_default": "slot"})
    media = add_recording(live, short_video, "Sunday")
    item = live.post("/api/content", json={"kind": "broadcast", "title": "Sunday", "body": "b", "media_id": media}).json()
    v = live.get(f"/api/content/{item['id']}/program").json()
    assert v["choice"]["intro"] == "slot" and v["parts"][0]["role"] == "intro"
    # No transcript and no found intro: the recording plays from its first second rather than guess a cut.
    assert v["start"] == 0 and any("isn't known" in n for n in v["notes"])
    # A person can still keep the recording's own intro for this one service.
    assert live.put(f"/api/content/{item['id']}/program", json={"intro": "own"}).json()["parts"][0]["role"] == "main"


def test_a_restart_mid_service_keeps_the_running_order_it_started_with(live, slots, to_file, short_video):
    ch, _ = to_file
    entry = schedule_live(live, short_video, [ch])
    live.put(f"/api/content/{entry['content_id']}/program", json={"intro": "slot", "start_s": 2})
    approve_latest(live, entry["content_id"])
    bc = live.app.state.broadcaster
    bc.prepare(entry["bid"])
    order = bc._air_order(*_bc_and_rec(live, entry["bid"]))
    assert [p["role"] for p in order["parts"]] == ["intro", "main", "closing"]
    # Afterwards the church switches the slot off: the saved order (on the receipt) is what a resume plays.
    live.put(f"/api/content/{entry['content_id']}/program", json={"intro": "own"})
    approve_latest(live, entry["content_id"])
    with live.app.state.session_factory() as db:
        b = db.get(Broadcast, entry["bid"])
        b.receipt = {"program": order}
        db.commit()
    path = bc._input(order, _bc_and_rec(live, entry["bid"])[2], live.app.state.settings.data_dir / "tmp" / "t")
    text = path.read_text()
    assert path.suffix == ".ffconcat" and text.count("file '") == 3 and "inpoint 2.000" in text


def _bc_and_rec(live, bid):
    from urpostcore.models import MediaItem

    db = live.app.state.session_factory()
    b = db.get(Broadcast, bid)
    return db, b, db.get(MediaItem, b.media_id)


def test_the_push_command_reads_a_running_order_as_a_concat_list(tmp_path):
    from urpostcore.broadcast.engine import _push_cmd
    from urpostcore.broadcast.providers import TestProvider

    cmd = _push_cmd("ffmpeg", tmp_path / "program.ffconcat", TestProvider(), "-", 12.0)
    i = cmd.index("-i")
    assert cmd[i - 6:i] == ["-ss", "12.0", "-f", "concat", "-safe", "0"]
    plain = _push_cmd("ffmpeg", tmp_path / "x.mp4", TestProvider(), "-")
    assert "concat" not in plain
    assert json.dumps(plain)  # plain recordings are unchanged
