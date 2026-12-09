"""Blackouts: stretches of a live service hidden on air (faded to black or a card, sound muted) without touching the
service video; added and changed after scheduling; presets in Settings; a piece not ready is cut, never shown."""

import subprocess
import threading
from pathlib import Path

import pytest

from conftest import approve_latest, FFMPEG, PASSWORD, add_person, add_recording, broadcast_done, needs_ffmpeg, schedule_live
from test_program import FileProvider, length, picture, rgb, upload
from urpostcore import blackout

pytestmark = needs_ffmpeg


@pytest.fixture(scope="module")
def bright_video(tmp_path_factory):
    """12 s of a bright test pattern with a tone, a keyframe every second (like the streambox's recordings)."""
    out = tmp_path_factory.mktemp("media") / "service.mp4"
    subprocess.run([FFMPEG, "-hide_banner", "-loglevel", "error", "-y",
                    "-f", "lavfi", "-i", "testsrc2=duration=12:size=320x240:rate=25",
                    "-f", "lavfi", "-i", "sine=frequency=440:duration=12",
                    "-c:v", "libx264", "-g", "25", "-bf", "0", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", str(out)], check=True)
    return out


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


def loudest(path: Path, at: float, secs: float) -> float:
    r = subprocess.run([FFMPEG, "-hide_banner", "-ss", str(at), "-t", str(secs), "-i", str(path), "-vn", "-af", "volumedetect",
                        "-f", "null", "-"], capture_output=True, text=True)
    line = next(ln for ln in r.stderr.splitlines() if "max_volume" in ln)
    return float(line.split("max_volume:")[1].split("dB")[0])


def wait_prepared():
    for t in threading.enumerate():
        if t.name == "program-prepare":
            t.join(timeout=120)


def test_fade_to_black_is_there_by_default_and_presets_are_checked(live, tmp_path):
    s = live.get("/api/blackouts/settings").json()
    assert [p["name"] for p in s["presets"]] == ["Fade to black"] and s["presets"][0]["mute"] and s["can_edit"]
    card = upload(live, picture(tmp_path, "blue", "card.png"), "image", "image/png")
    presets = s["presets"] + [{"name": "We'll be right back", "fade_s": 1, "look": "picture", "media_id": card, "mute": True,
                               "message": "We'll be right back"}]
    r = live.put("/api/blackouts/settings", json={"presets": presets, "default": s["default"]})
    assert r.status_code == 200, r.text
    assert len(r.json()["presets"]) == 2 and r.json()["presets"][1]["media"]["id"] == card
    bad = live.put("/api/blackouts/settings", json={"presets": [{"name": "Slow", "fade_s": 9}]})
    assert bad.status_code == 422 and "fade" in bad.text
    assert live.put("/api/blackouts/settings", json={"presets": [{"name": "Pic", "look": "picture"}]}).status_code == 422
    assert live.put("/api/blackouts/settings", json={"presets": []}).status_code == 422
    # A picture a preset shows can't be deleted from the library.
    r = live.delete(f"/api/library/{card}")
    assert r.status_code == 409 and "blackout preset" in r.text


def test_blackouts_are_added_after_scheduling_and_checked(live, to_file, bright_video):
    ch, _ = to_file
    entry = schedule_live(live, bright_video, [ch])
    cid = entry["content_id"]
    v = live.get(f"/api/content/{cid}/blackouts").json()
    assert v["possible"] and v["items"] == [] and v["duration"] == pytest.approx(12, abs=0.2) and v["can_edit"]
    r = live.put(f"/api/content/{cid}/blackouts", json={"items": [{"start_s": 4, "end_s": 7}, {"start_s": 6.5, "end_s": 9}]})
    assert r.status_code == 422 and "overlap" in r.text
    assert live.put(f"/api/content/{cid}/blackouts", json={"items": [{"start_s": 30, "end_s": 40}]}).status_code == 422
    assert live.put(f"/api/content/{cid}/blackouts", json={"items": [{"start_s": 5, "end_s": 5.2}]}).status_code == 422
    r = live.put(f"/api/content/{cid}/blackouts", json={"items": [{"start_s": 8, "end_s": 9.5, "note": "second"}, {"start_s": 2, "end_s": 3}]})
    assert r.status_code == 200, r.text
    assert [(b["start_s"], b["end_s"]) for b in r.json()["items"]] == [(2, 3), (8, 9.5)]
    assert r.json()["items"][0]["preset_name"] == "Fade to black"
    # Phase 2: blackouts are part of the revision. Saving wrote revision 2, which needs approval; revision 1 keeps airing.
    c = live.get(f"/api/content/{cid}").json()
    assert len(c["revisions"]) == 2 and not c["revisions"][1]["approved"] and c["airs"]["state"] == "scheduled" and c["airs"]["rev"] == 1
    svc = live.get(f"/api/services/{cid}").json()
    assert svc["stage"] == "needs_approval" and svc["approval"]["changes"] == ["blackouts"] and svc["approval"]["airing_rev"] == 1
    # Saving the same again makes no new revision.
    r = live.put(f"/api/content/{cid}/blackouts", json={"items": r.json()["items"]})
    assert r.status_code == 200 and live.get(f"/api/content/{cid}").json()["latest_rev"] == 2
    approve_latest(live, cid)
    assert live.get(f"/api/content/{cid}").json()["airs"]["rev"] == 2  # approving moved the calendar entry
    # A producer can add them; a viewer can't.
    add_person(live, "viewer@example.org", "viewer")
    from fastapi.testclient import TestClient
    vw = TestClient(live.app)
    assert vw.post("/api/auth/login", json={"email": "viewer@example.org", "password": PASSWORD}).status_code == 200
    assert vw.put(f"/api/content/{cid}/blackouts", json={"items": []}).status_code == 403
    assert vw.get(f"/api/content/{cid}/blackouts").json()["can_edit"] is False


def test_a_blackout_goes_out_black_and_silent_and_the_rest_is_untouched(live, to_file, bright_video):
    ch, folder = to_file
    entry = schedule_live(live, bright_video, [ch])
    cid = entry["content_id"]
    r = live.put(f"/api/content/{cid}/blackouts", json={"items": [{"start_s": 4.0, "end_s": 7.0}]})
    assert r.status_code == 200, r.text
    approve_latest(live, entry["content_id"])
    wait_prepared()
    bc = live.app.state.broadcaster
    bc.prepare(entry["bid"])
    assert live.get(f"/api/content/{cid}/blackouts").json()["items"][0]["ready"]
    assert bc.start(entry["bid"])
    done = broadcast_done(live, entry["id"])
    assert done["status"] == "completed" and {d["status"] for d in done["destinations"]} == {"ended"}
    assert [p["role"] for p in done["receipt"]["program"]["parts"]] == ["main", "blackout", "main"]
    aired = next(folder.glob("*.flv"))
    assert length(aired) == pytest.approx(12, abs=0.4)  # same length: hidden, not cut
    for t in (1.0, 2.5, 8.5, 11.0):
        assert sum(rgb(aired, t)) > 150, t  # the test pattern
    for t in (4.0, 5.0, 6.0, 6.9):
        assert sum(rgb(aired, t)) < 12, t  # black for the whole range, from its first second
    assert loudest(aired, 4.0, 3.0) < -60  # silent
    assert loudest(aired, 1.0, 2.0) > -30 and loudest(aired, 8.5, 2.0) > -30
    # The library file itself is never changed.
    m = live.get(f"/api/library/{live.get(f'/api/content/{cid}').json()['media_id']}").json()
    assert m["size"] == bright_video.stat().st_size


def test_a_card_preset_shows_its_picture(live, to_file, bright_video, tmp_path):
    ch, folder = to_file
    card = upload(live, picture(tmp_path, "blue", "card.png"), "image", "image/png")
    s = live.get("/api/blackouts/settings").json()
    r = live.put("/api/blackouts/settings", json={"presets": s["presets"] + [
        {"id": "brb", "name": "Back soon", "fade_s": 0.3, "look": "picture", "media_id": card, "mute": False, "message": "Back soon"}]})
    assert r.status_code == 200, r.text
    entry = schedule_live(live, bright_video, [ch])
    assert live.put(f"/api/content/{entry['content_id']}/blackouts",
                    json={"items": [{"start_s": 3, "end_s": 6, "preset": "brb"}]}).status_code == 200
    approve_latest(live, entry["content_id"])
    wait_prepared()
    bc = live.app.state.broadcaster
    bc.prepare(entry["bid"])
    assert bc.start(entry["bid"])
    assert broadcast_done(live, entry["id"])["status"] == "completed"
    aired = next(folder.glob("*.flv"))
    r_, g_, b_ = rgb(aired, 4.5)
    assert b_ > 60 and r_ < 30  # the blue card (the picture sits on black, letterboxed), not the pattern
    assert loudest(aired, 3.5, 2.0) > -30  # this preset doesn't mute


def test_a_piece_not_ready_at_go_live_is_cut_out_never_shown(live, to_file, bright_video):
    ch, folder = to_file
    entry = schedule_live(live, bright_video, [ch])
    assert live.put(f"/api/content/{entry['content_id']}/blackouts", json={"items": [{"start_s": 4.0, "end_s": 7.0}]}).status_code == 200
    approve_latest(live, entry["content_id"])
    wait_prepared()
    for f in (live.app.state.settings.data_dir / "tmp" / "blackouts").rglob("*.mp4"):
        f.unlink()
    bc = live.app.state.broadcaster
    assert bc.start(entry["bid"])
    done = broadcast_done(live, entry["id"])
    order = done["receipt"]["program"]
    assert [p["role"] for p in order["parts"]] == ["main", "main"]
    assert any("cut out" in n for n in order["notes"])
    aired = next(folder.glob("*.flv"))
    assert length(aired) < 9  # 3 s and the fades (keyframe to keyframe) are gone
    assert length(aired) > 6


def test_blackouts_cant_change_while_on_air(live, to_file, bright_video):
    """A service on air keeps the running order it started with. A change saved meanwhile is the next revision and
    never reaches the broadcast that is running, even when approved; an emergency hide is refused outright."""
    ch, _ = to_file
    entry = schedule_live(live, bright_video, [ch])
    bc = live.app.state.broadcaster
    assert bc.start(entry["bid"])
    r = live.put(f"/api/content/{entry['content_id']}/blackouts", json={"items": [{"start_s": 9, "end_s": 10}]})
    assert r.status_code == 200 and r.json()["items"][0]["start_s"] == 9
    h = live.post(f"/api/services/{entry['content_id']}/hides", json={"start_s": 9, "end_s": 10})
    assert h.status_code == 409 and "on air" in h.text
    approve_latest(live, entry["content_id"])
    done = broadcast_done(live, entry["id"])
    assert "program" not in done["receipt"]  # it played the recording as it started: no blackout reached it


def test_cut_only_drops_each_range_with_its_fades():
    rows = [{"id": "a", "start_s": 10, "end_s": 20}, {"id": "b", "start_s": 20.5, "end_s": 30}]
    order = blackout.cut_only(rows, None, Path("/x.mp4"), 100)
    assert [(p["inpoint"], p.get("outpoint")) for p in order["parts"]] == [(0.0, 9.0), (31.0, None)]
    assert order["total"] == pytest.approx(9 + 69)
    assert blackout.cut_only([], None, Path("/x.mp4"), 100) is None
    # With a start and an end (trims) it keeps inside them.
    order = blackout.cut_only(rows, None, Path("/x.mp4"), 100, start=5, end=80)
    assert [(p["inpoint"], p.get("outpoint")) for p in order["parts"]] == [(5.0, 9.0), (31.0, 80.0)]


def test_the_piece_command_places_fades_inside_the_piece():
    span = {"k1": 100.0, "k2": 112.0, "windows": [{"start_s": 102.0, "end_s": 110.0, "preset": dict(blackout.DEFAULT_PRESET)}]}
    sig = {"video": {"width": 1920, "height": 1080, "fps": "60/1"}, "audio": {"rate": 48000, "channels": 2}, "timescale": 90000}
    cmd = " ".join(blackout.encode_cmd("ffmpeg", Path("/r.mp4"), span, sig, [None], Path("/o.mp4")))
    assert "fade=t=in:st=1.450:d=0.500:alpha=1" in cmd and "fade=t=out:st=10.000:d=0.500:alpha=1" in cmd
    assert "repeat-headers=1" in cmd and "-video_track_timescale 90000" in cmd and "-ss 100.000000" in cmd
    assert "(1.950-t)/0.500,(t-10.050)/0.500" in cmd


def test_plan_b_warns_that_the_downloaded_recording_still_has_them(live, to_file, bright_video):
    ch, _ = to_file
    entry = schedule_live(live, bright_video, [ch])
    assert live.put(f"/api/content/{entry['content_id']}/blackouts", json={"items": [{"start_s": 4, "end_s": 6}]}).status_code == 200
    approve_latest(live, entry["content_id"])
    assert live.get(f"/api/planb/{entry['id']}").json()["blackouts"] == [{"start_s": 4.0, "end_s": 6.0}]


def test_a_late_join_seeks_inside_a_split_service(tmp_path, bright_video):
    """The concat list carries each piece's length, so a reconnect or late join can seek into it (without, the demuxer
    said "could not seek" and started from the top on a real 46-minute recording)."""
    from urpostcore import program
    parts = [{"role": "main", "file": str(bright_video), "inpoint": 0, "outpoint": 4.0, "seconds": 4.0},
             {"role": "main", "file": str(bright_video), "inpoint": 8.0, "seconds": 4.0}]
    lst = program.concat_file(tmp_path, parts)
    out = tmp_path / "join.flv"
    subprocess.run([FFMPEG, "-hide_banner", "-loglevel", "error", "-y", "-ss", "5", "-f", "concat", "-safe", "0", "-i", str(lst),
                    "-c", "copy", "-f", "flv", str(out)], check=True)
    assert 2.5 < length(out) < 4.5  # from about 5 s of the order to its end, not the whole 8 s from the top
