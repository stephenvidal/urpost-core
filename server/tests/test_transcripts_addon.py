"""The transcripts add-on, run end to end through the real API with a fake speech recognizer."""

import sys
from pathlib import Path

from test_addons import addon_client, make_token

sys.path.insert(0, str(Path(__file__).parents[2] / "addons" / "transcripts"))
import transcripts_addon as ta  # noqa: E402

SEGMENTS = [{"start": 0.0, "end": 2.5, "text": "Welcome, church."}, {"start": 2.5, "end": 65.25, "text": "Open your Bibles to Acts two."}]


class Fake:
    def __init__(self, segments=None, fail=None):
        self.segments, self.fail, self.heard = SEGMENTS if segments is None else segments, fail, None

    def transcribe(self, path, on_segment):
        self.heard = Path(path).read_bytes()
        if self.fail:
            raise RuntimeError(self.fail)
        for s in self.segments:
            on_segment(s["end"], 100.0)
        return "en", list(self.segments)


def upload(owner, kind="recording"):
    r = owner.post("/api/library", files={"file": ("sunday.mp4", b"VIDEOBYTES", "video/mp4")}, data={"kind": kind, "title": "Sunday"})
    assert r.status_code == 201
    return r.json()


def ask(owner, m):
    """Nothing runs by itself: a person asks for the transcript."""
    return owner.post("/api/jobs", json={"kind": "transcribe", "subject": {"media_id": m["id"]}})


def token(owner):
    return make_token(owner, scopes=["jobs.work", "media.read", "media.attach"], kinds=("transcribe",), name="Transcripts")


def test_captions_format():
    assert ta.to_vtt(SEGMENTS).startswith("WEBVTT\n\n00:00:00.000 --> 00:00:02.500\nWelcome, church.")
    srt = ta.to_srt(SEGMENTS)
    assert srt.startswith("1\n00:00:00,000 --> 00:00:02,500\n") and "2\n00:00:02,500 --> 00:01:05,250\nOpen your Bibles" in srt


def test_nothing_is_queued_by_itself_and_asking_needs_an_addon_that_takes_it(app, owner):
    m0 = upload(owner)
    assert owner.get("/api/jobs").json() == [] and ask(owner, m0).status_code == 409  # no add-on is on
    token(owner)
    m = upload(owner)
    assert owner.get("/api/jobs").json() == []  # an add-on being on starts nothing
    assert ask(owner, m).status_code == 201
    jobs = owner.get("/api/jobs").json()
    assert [(j["kind"], j["subject"]) for j in jobs] == [("transcribe", {"media_id": m["id"]})]


def test_the_same_work_is_not_queued_twice(app, owner):
    token(owner)
    m = upload(owner)
    assert ask(owner, m).status_code == 201 and ask(owner, m).status_code == 409
    assert owner.get("/api/jobs/kinds").json() == ["transcribe"]


def test_a_recording_gets_its_transcript_and_captions(app, owner):
    t = token(owner)
    m = upload(owner)
    ask(owner, m)
    client, fake = addon_client(app, t["token"]), Fake()
    assert ta.work_once(client, fake) is True and ta.work_once(client, fake) is False
    assert fake.heard == b"VIDEOBYTES"  # it downloaded the recording through the API
    job = owner.get("/api/jobs").json()[0]
    assert job["status"] == "succeeded" and job["result"]["language"] == "en" and job["result"]["segments"] == 2
    children = [x for x in owner.get("/api/library").json() if x["parent_id"] == m["id"]]
    assert sorted(c["filename"] for c in children) == ["captions.srt", "captions.vtt", "transcript.json"]
    doc = next(c for c in children if c["filename"] == "transcript.json")
    body = owner.get(f"/api/library/{doc['id']}/file").json()
    assert body["segments"] == SEGMENTS and body["language"] == "en"


def test_silence_makes_a_transcript_but_no_empty_caption_files(app, owner):
    t = token(owner)
    m = upload(owner)
    ask(owner, m)
    ta.work_once(addon_client(app, t["token"]), Fake(segments=[]))
    names = sorted(x["filename"] for x in owner.get("/api/library").json() if x["parent_id"] == m["id"])
    assert names == ["transcript.json"]


def test_a_recognizer_failure_is_reported_and_retried(app, owner):
    t = token(owner)
    ask(owner, upload(owner))
    ta.work_once(addon_client(app, t["token"]), Fake(fail="the connection dropped"))
    job = owner.get("/api/jobs").json()[0]
    assert job["status"] == "queued" and "the connection dropped" in job["error"] and job["attempts"] == 1


def test_this_key_can_neither_approve_nor_write_drafts(app, owner):
    c = addon_client(app, token(owner)["token"])
    assert c.post("/api/addon/drafts", json={"body": "x"}).status_code == 403
    assert c.post("/api/content/1/revisions/1/approve").status_code == 401


def test_failures_are_explained_and_a_broken_install_is_not_retried():
    msg, retry = ta.explain(TypeError("open() got an unexpected keyword argument 'metadata_errors'"))
    assert "out of step" in msg and retry is False
    assert ta.explain(RuntimeError("faster-whisper isn't installed on this add-on"))[1] is False
    assert ta.explain(ta.httpx.ConnectError("boom"))[1] is True
    assert ta.explain(RuntimeError("odd"))  == ("odd", True)


def test_a_broken_install_fails_at_once_with_the_reason(app, owner):
    t = token(owner)
    ask(owner, upload(owner))
    assert ta.work_once(addon_client(app, t["token"]), Fake(fail="open() got an unexpected keyword argument 'metadata_errors'"))
    j = owner.get("/api/jobs").json()[0]
    assert j["status"] == "failed" and j["attempts"] == 1 and "out of step" in j["error"]


def test_real_audio_decodes_through_the_installed_speech_tool(tmp_path):
    """Catches the October version clash (faster-whisper calling av.open(metadata_errors=...) on a PyAV that dropped it)."""
    import shutil
    import subprocess

    import pytest

    audio = pytest.importorskip("faster_whisper.audio")
    if not shutil.which("ffmpeg"):
        pytest.skip("needs ffmpeg")
    f = tmp_path / "tone.m4a"
    subprocess.run(["ffmpeg", "-loglevel", "error", "-f", "lavfi", "-i", "sine=frequency=440:duration=2", str(f)], check=True)
    assert len(audio.decode_audio(str(f))) > 16000


def test_progress_stage_worker_and_why_a_try_stopped_reach_the_job(app, owner):
    from datetime import timedelta

    from sqlalchemy import update

    from urpostcore import addons
    from urpostcore.models import Job

    t = token(owner)
    m = upload(owner)
    ask(owner, m)
    client = addon_client(app, t["token"])
    job = client.post("/api/addon/jobs/lease", json={"kinds": ["transcribe"]}).json()["job"]
    assert job["worker"] == "Transcripts" and job["stage"] == "Starting" and job["max_attempts"] == 3
    client.post(f"/api/addon/jobs/{job['id']}/heartbeat", json={"progress": 0.4, "stage": "Transcribing, 31:00 of 1:18:00 heard", "worker": "church-pc"})
    row = owner.get("/api/jobs").json()[0]
    assert (row["progress"], row["stage"], row["worker"]) == (0.4, "Transcribing, 31:00 of 1:18:00 heard", "church-pc")
    # the add-on goes silent: when the lease runs out the job says who stopped, doing what, and goes back in line
    with app.state.session_factory() as db:
        db.execute(update(Job).where(Job.id == job["id"]).values(lease_until=addons.now() - timedelta(seconds=1)))
        db.commit()
    client.post("/api/addon/jobs/lease", json={"kinds": ["transcribe"]})
    row = owner.get("/api/jobs").json()[0]
    assert row["status"] == "queued" and "church-pc stopped answering while it was transcribing" in row["error"]


def test_a_dropped_download_carries_on_from_what_is_on_disk(tmp_path, monkeypatch):
    import contextlib

    import httpx

    data = bytes(range(256)) * 40
    calls = []

    class Resp:
        def __init__(self, start, drop):
            self.status_code, self.start, self.drop = (206 if start else 200), start, drop
            self.headers = {"content-length": str(len(data) - start)}

        def raise_for_status(self):
            pass

        def iter_bytes(self, n=0):
            yield data[self.start:self.start + 3000]
            if self.drop:
                raise httpx.ReadError("connection reset")
            yield data[self.start + 3000:]

    class Client:
        @contextlib.contextmanager
        def stream(self, method, url, headers=None):
            start = int((headers or {}).get("Range", "bytes=0-")[6:-1])
            calls.append(start)
            yield Resp(start, drop=len(calls) == 1)

    monkeypatch.setattr(ta.time, "sleep", lambda s: None)
    seen = []
    dest = tmp_path / "f"
    ta._download(Client(), 1, dest, lambda have, total: seen.append((have, total)))
    assert dest.read_bytes() == data and calls == [0, 3000] and seen[-1] == (len(data), len(data))


def test_merging_pieces_keeps_recording_time_and_drops_what_was_heard_twice():
    kept = []
    # piece 1 runs 0..25 s (10 s piece + 15 s overlap): a line that crosses the 10 s cut is kept whole, one that starts after it is left to piece 2
    ta.merge_piece(kept, [{"start": 1, "end": 4, "text": "a"}, {"start": 8, "end": 13, "text": "b"}, {"start": 14, "end": 18, "text": "c"}], 0, 10)
    # piece 2 starts at 10 s: its first line is the tail of "b" (already kept), then "c" heard properly
    ta.merge_piece(kept, [{"start": 0, "end": 2.5, "text": "b-tail"}, {"start": 4, "end": 8, "text": "c"}, {"start": 9, "end": 12, "text": "d"}], 10, None)
    assert [(s["start"], s["end"], s["text"]) for s in kept] == [(1, 4, "a"), (8, 13, "b"), (14, 18, "c"), (19, 22, "d")]


def test_a_long_recording_is_heard_in_pieces_with_bounded_size(tmp_path, monkeypatch):
    import shutil
    import subprocess

    import pytest

    if not shutil.which("ffmpeg"):
        pytest.skip("needs ffmpeg")
    src = tmp_path / "rec.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "sine=frequency=440:duration=50", "-c:a", "aac", str(src)], check=True)
    wav = ta._audio_only(src)
    assert wav.suffix == ".wav" and not src.exists() and abs(ta._wav_seconds(wav) - 50) < 0.5
    monkeypatch.setattr(ta, "CHUNK_S", 20.0)

    heard = []

    class PieceEngine:
        def transcribe(self, path, on_segment):
            n = ta._wav_seconds(Path(path))
            heard.append(round(n))
            on_segment(n, n)
            return "en", [{"start": 2, "end": 5, "text": f"part {len(heard)}"}]

    st = ta.Status()
    lang, segs = ta._in_pieces(wav, ta._wav_seconds(wav), PieceEngine(), st)
    assert heard == [35, 30]  # 20 s + 15 s overlap, then the last 30 s (no piece shorter than the overlap)
    assert [(s["start"], s["text"]) for s in segs] == [(2, "part 1"), (22, "part 2")]
    assert "part 2 of 2" in st.stage and st.progress > 0.9


def test_word_times_move_with_their_piece_into_recording_time():
    kept = ta.merge_piece([], [{"start": 1, "end": 2, "text": "Amen", "words": [{"start": 1.0, "end": 1.5, "word": "Amen"}]}], 300, None)
    assert kept[0]["words"] == [{"start": 301.0, "end": 301.5, "word": "Amen"}]
