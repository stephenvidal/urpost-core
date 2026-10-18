"""Keeping a broadcast on air: drops, dead ingest addresses, late starts, restarts, a backup feed.

Each test replaces the Test channel's provider with one that misbehaves on purpose, then checks that the
service stays in step with its clock and that the receipt tells the truth. These are the lessons of the real
failures on Oct 6, 2026, carried over with the engine."""

import json
import time
from datetime import datetime, timedelta

import pytest
from sqlalchemy import select

from conftest import broadcast_done, needs_ffmpeg, schedule_live, wait_until
from urpostcore.broadcast import engine as pub
from urpostcore.broadcast.providers import BroadcastCtx, TestProvider
from urpostcore.models import AuditEvent, Broadcast, now as utcnow
from urpostcore.platforms import ProviderError

pytestmark = needs_ffmpeg


@pytest.fixture
def fast(monkeypatch):
    for name, value in {"RECONNECT_BASE_S": 0.2, "QUICK_FAIL_S": 3, "RETRY_START_S": 2, "ALERT_GAP_S": 0,
                        "RESUME_MIN_LEFT_S": 2, "JOIN_LATE_S": 1}.items():
        monkeypatch.setattr(pub, name, value)


class Scripted(TestProvider):
    """Plays to the null muxer, except where a test says otherwise."""

    def __init__(self, die_after: list[float | None] | None = None, targets: list[str] | None = None, fail_starts: int = 0):
        self.die_after = list(die_after or [])  # per run: stop after N seconds of output (None: play to the end)
        self._targets = targets
        self.fail_starts = fail_starts
        self.runs: list[str] = []

    def go_live(self, ch, secrets, state, ctx):
        if self.fail_starts:
            self.fail_starts -= 1
            raise ProviderError("the platform didn't answer in time")
        return {"target": (self._targets or ["-"])[0]}

    def targets(self, state, primary):
        return self._targets or [primary]

    def output_args(self, target):
        self.runs.append(target)
        if target.startswith("dead:"):
            return ["-f", "flv", "/no/such/folder/out.flv"]  # an address that refuses at once
        cut = self.die_after.pop(0) if self.die_after else None
        return [*(["-t", str(cut)] if cut else []), "-f", "null", "-"]


def setup(c, video, provider):
    ch = c.post("/api/channels", json={"provider": "test", "name": "Test channel"}).json()
    c.app.state.broadcaster.providers["test"] = provider
    return schedule_live(c, video, [ch["id"]], title="Midweek")


def run_to_end(c, entry, limit=60):
    assert c.app.state.broadcaster.start(entry["bid"])
    return broadcast_done(c, entry["id"], limit)


def outcome(done):
    return done["receipt"]["destinations"]["Test channel"]


def dest_events(app, bid):
    with app.state.session_factory() as db:
        return [e.detail["status"] for e in db.scalars(select(AuditEvent).where(
            AuditEvent.action == "broadcast.destination", AuditEvent.subject == str(bid)).order_by(AuditEvent.id))]


def test_a_dropped_push_reconnects_at_the_right_point(live, long_video, fast):
    entry = setup(live, long_video, Scripted(die_after=[3]))
    t = time.time()
    done = run_to_end(live, entry)
    took = time.time() - t
    out = outcome(done)
    assert out["status"] == "ended" and out["drops"] == 1, out
    assert done["destinations"][0]["status"] == "ended"
    reconnect = next(e for e in out["events"] if e["event"] == "reconnect")
    assert 1 <= reconnect["at_s"] <= 4  # picked up where the service was, not from the start
    assert took < 12 + 8  # and still ended on time
    assert dest_events(live.app, entry["bid"]) == ["dropped", "back"]
    assert "Recovered from 1 drop" in out["summary"]
    assert all(datetime.fromisoformat(e["at"]).utcoffset() is not None for e in out["events"])


def test_failed_connections_move_to_the_next_ingest_address(live, long_video, fast):
    prov = Scripted(targets=["dead:primary", "-"])
    done = run_to_end(live, setup(live, long_video, prov))
    out = outcome(done)
    assert prov.runs[:2] == ["dead:primary"] * 2 and prov.runs[2] == "-"  # two tries, then the next address
    assert out["status"] in {"ended", "interrupted"} and out["drops"] == 2, out
    assert done["destinations"][0]["status"] == "ended"
    assert any(e["event"] == "reconnect" and e["via"] == 1 for e in out["events"])


def test_a_destination_that_cannot_start_joins_in_progress(live, long_video, fast):
    entry = setup(live, long_video, Scripted(fail_starts=1))
    done = run_to_end(live, entry)
    out = outcome(done)
    assert out["status"] in {"ended", "interrupted"} and done["destinations"][0]["status"] == "ended", out
    assert [e["event"] for e in out["events"]][:2] == ["start_failed", "joined"]
    assert 1 <= next(e for e in out["events"] if e["event"] == "joined")["at_s"] <= 4
    assert dest_events(live.app, entry["bid"])[0] == "retrying"


def test_a_push_that_never_recovers_is_reported_as_failed(live, long_video, fast):
    entry = setup(live, long_video, Scripted(targets=["dead:primary"]))
    done = run_to_end(live, entry)
    out = outcome(done)
    assert out["status"] == "failed" and out["drops"] >= 2, out
    assert done["destinations"][0]["status"] == "failed" and "Off air for" in done["destinations"][0]["error"]
    assert dest_events(live.app, entry["bid"])[0] == "dropped"
    cal = live.get("/api/calendar").json()[0]
    assert cal["status"] == "failed" and cal["deliveries"][0]["status"] == "failed"  # an honest receipt in the calendar


def test_a_restart_mid_broadcast_picks_up_at_the_right_point(live, long_video, fast):
    entry = setup(live, long_video, Scripted())
    with live.app.state.session_factory() as db:
        row = db.get(Broadcast, entry["bid"])
        row.status, row.started_at = "live", utcnow() - timedelta(seconds=5)
        db.commit()
    assert live.app.state.broadcaster.recover_after_restart() == 0  # nobody needs to decide anything
    done = broadcast_done(live, entry["id"])
    out = outcome(done)
    assert 4 <= next(e for e in out["events"] if e["event"] == "joined")["at_s"] <= 7  # where the service was, never the start
    assert out["status"] == "ended"


def test_a_restart_after_the_service_would_have_ended_waits_for_a_person(live, long_video, fast):
    entry = setup(live, long_video, Scripted())
    with live.app.state.session_factory() as db:
        row = db.get(Broadcast, entry["bid"])
        row.status, row.started_at = "live", utcnow() - timedelta(minutes=5)
        db.commit()
    bc = live.app.state.broadcaster
    assert bc.recover_after_restart() == 1
    assert live.get(f"/api/broadcasts/{entry['id']}").json()["status"] == "recovery_required"
    assert live.get("/api/calendar").json()[0]["status"] == "failed"
    # Closing it by hand writes the receipt and makes it final.
    entry2 = setup(live, long_video, Scripted())
    with live.app.state.session_factory() as db:
        row = db.get(Broadcast, entry2["bid"])
        row.status, row.started_at = "live", utcnow() - timedelta(minutes=5)
        db.commit()
    bc.recover_after_restart()
    assert live.post(f"/api/broadcasts/{entry2['id']}/close").status_code == 200
    assert live.get(f"/api/broadcasts/{entry2['id']}").json()["status"] == "completed"
    assert live.post(f"/api/broadcasts/{entry2['id']}/close").status_code == 409  # only once


def test_progress_file_parsing(tmp_path):
    f = tmp_path / "p.progress"
    f.write_text("frame=10\nout_time_us=N/A\nprogress=continue\nframe=50\nout_time_us=2000000\nprogress=continue\n")
    assert pub._read_progress(f) == 2.0
    assert pub._read_progress(tmp_path / "missing") is None


def test_preflight_runs_the_latest_stage_once():
    from urpostcore.broadcast.preflight import due_stage

    def row(minutes, checks=None):
        return Broadcast(publish_at=utcnow() + timedelta(minutes=minutes), checks=checks or {})

    assert due_stage(row(30 * 60), utcnow()) is None  # more than a day out
    assert due_stage(row(20 * 60), utcnow()) == "day"
    assert due_stage(row(50), utcnow()) == "hour"
    assert due_stage(row(50, {"hour": {}}), utcnow()) is None
    assert due_stage(row(10, {"hour": {}}), utcnow()) == "final"
    assert due_stage(row(2), utcnow()) is None  # too close to going live


def test_preflight_catches_a_missing_recording(live, long_video, fast):
    from urpostcore.broadcast import preflight
    from urpostcore.models import MediaItem
    from urpostcore.storage import media_path

    entry = setup(live, long_video, Scripted())
    bc = live.app.state.broadcaster
    assert bc.prime(entry["bid"])
    wait_until(lambda: live.get(f"/api/broadcasts/{entry['id']}").json()["status"] == "primed", 10, 0.1)
    ok = preflight.run(bc, entry["bid"], "manual")
    assert ok["ok"], ok
    with live.app.state.session_factory() as db:
        media_path(bc.settings.media_dir, db.scalars(select(MediaItem)).first()).unlink()
    res = preflight.run(bc, entry["bid"], "manual")
    assert not res["ok"]
    assert next(i for i in res["items"] if i["label"] == "The recording is on the server")["ok"] is False
    shown = live.get(f"/api/broadcasts/{entry['id']}").json()["checks"]["manual"]
    assert shown["ok"] is False  # the app shows the same result
    # a plain ISO time with its offset, so the app can sort checks by when they ran (a stray "Z" made it unreadable)
    assert datetime.fromisoformat(shown["at"]).utcoffset() is not None and not shown["at"].endswith("Z")


def test_the_broadcast_view_sees_live_health(live, long_video, fast, monkeypatch):
    """Drops and time off air so far are saved while the service runs, then cleared from view."""
    monkeypatch.setattr(pub, "LIVE_WRITE_S", 0.5)
    entry = setup(live, long_video, Scripted(die_after=[3]))
    assert live.app.state.broadcaster.start(entry["bid"])
    seen = []
    deadline = time.time() + 30
    while time.time() < deadline:
        cur = live.get(f"/api/broadcasts/{entry['id']}").json()
        if cur["status"] == "completed":
            break
        if cur["destinations"] and (health := cur["destinations"][0]["live"]) is not None:
            seen.append(health)
        time.sleep(0.3)
    assert seen, "no live health was ever shown"
    assert any(s["phase"] == "up" and s["drops"] == 0 for s in seen)  # on air before the drop
    after = [s for s in seen if s["drops"] == 1]
    assert after and any(s["phase"] == "up" for s in after), after
    assert all(s["position_s"] is None or 0 <= s["position_s"] <= 13 for s in seen)


def test_a_push_that_does_not_let_go_is_stopped_at_the_end(live, long_video, fast, monkeypatch):
    """Oct 6, 8:20 PM: the Facebook push never exited and ran to the 300-second timeout. Here ffmpeg plays the
    whole recording, then the process hangs on; it must be stopped OVERRUN_S after the end, not at the timeout."""
    monkeypatch.setattr(pub, "OVERRUN_S", 2)
    real = pub._push_cmd

    def hangs_after(*args, **kwargs):
        return ["sh", "-c", '"$@"; exec sleep 300', "sh", *real(*args, **kwargs)]

    monkeypatch.setattr(pub, "_push_cmd", hangs_after)
    t = time.time()
    done = run_to_end(live, setup(live, long_video, Scripted()), limit=40)
    out = outcome(done)
    assert any(e["event"] == "overrun_stopped" for e in out["events"]), out["events"]
    assert out["status"] == "ended" and out["drops"] == 0, out
    assert time.time() - t < 12 + 2 + 8  # ended on time, far from the 300-second timeout
    assert done["reason"] == "finished"


class WithBackup(Scripted):
    """Like YouTube: a main address plus a backup ingest that takes the same stream in parallel."""

    def __init__(self, die_after=None, backup_die_after=None):
        super().__init__(die_after=die_after)
        self.backup_die_after = list(backup_die_after or [])
        self.backup_runs = 0

    def backup_targets(self, state):
        return ["backup:1"]

    def output_args(self, target):
        if target.startswith("backup:"):
            self.backup_runs += 1
            cut = self.backup_die_after.pop(0) if self.backup_die_after else None
            return [*(["-t", str(cut)] if cut else []), "-f", "null", "-"]
        return super().output_args(target)


@pytest.fixture
def backup_on(live):
    live.app.state.broadcaster.settings.youtube_backup_feed = True


def test_the_backup_feed_keeps_viewers_on_air_through_a_main_feed_drop(live, long_video, fast, backup_on):
    prov = WithBackup(die_after=[3])
    entry = setup(live, long_video, prov)
    t = time.time()
    done = run_to_end(live, entry)
    out = outcome(done)
    assert prov.backup_runs == 1  # one backup feed, ran the whole service
    assert out["main_feed"]["drops"] == 1 and out["backup_feed"]["drops"] == 0
    assert out["off_air_s"] == 0 and out["status"] == "ended"  # viewers never lost the picture
    assert "backup feed kept viewers on air" in out["summary"]
    assert any(e["event"] == "backup_started" for e in out["events"])
    assert time.time() - t < 12 + 8
    with live.app.state.session_factory() as db:
        detail = [e.detail["detail"] for e in db.scalars(select(AuditEvent).where(AuditEvent.action == "broadcast.destination"))]
    assert detail and "backup feed is still on air" in detail[0]  # the drop alert says the backup carries it


def test_a_backup_feed_drop_raises_no_alarm(live, long_video, fast, backup_on):
    prov = WithBackup(backup_die_after=[3])
    entry = setup(live, long_video, prov)
    out = outcome(run_to_end(live, entry))
    assert out["backup_feed"]["drops"] == 1 and prov.backup_runs == 2  # it reconnected by itself
    assert out["main_feed"]["drops"] == 0 and out["status"] == "ended" and out["summary"] == ""
    assert dest_events(live.app, entry["bid"]) == []  # nothing for people to act on


def test_no_backup_feed_unless_turned_on(live, long_video, fast):
    prov = WithBackup()
    out = outcome(run_to_end(live, setup(live, long_video, prov)))
    assert prov.backup_runs == 0 and "backup_feed" not in out


def test_the_main_feed_never_rotates_onto_the_backup_address(live, long_video, fast, backup_on):
    """Two pushes to one backup ingest would fight. When the main address keeps failing, the main feed retries
    its own addresses while the backup feed carries the service."""

    class MainDead(WithBackup):
        def targets(self, state, primary):
            return ["dead:main", "dead:main-plain", "backup:1"]  # like YouTube: backup addresses come last

    prov = MainDead()
    done = run_to_end(live, setup(live, long_video, prov))
    assert "backup:1" not in prov.runs  # the main feed never touched the backup address
    assert outcome(done)["backup_feed"]["drops"] == 0 and prov.backup_runs == 1


def test_viewer_time_off_air_counts_only_when_both_feeds_are_down():
    main, backup = pub._Push(1, None, None, {}, {}), pub._Push(1, None, None, {}, {})
    main.backup, backup.backup_of = backup, main
    main.phase, backup.phase = "up", "up"
    assert not (main.is_off and backup.is_off)
    main.phase = "down"
    assert main.is_off and not backup.is_off  # backup carries it: viewers still on air
    backup.phase, backup.off_since = "up", 1.0  # relaunched but not confirmed back yet
    assert backup.is_off
    main.phase, backup.phase = "done", "done"  # the recording ended: that isn't time off air
    assert not main.is_off and not backup.is_off


def test_viewer_off_air_is_the_overlap_of_both_feeds_outages():
    a = [(10.0, 40.0)]  # main off 10..40
    assert pub.overlap_s(a, [(30.0, 50.0)]) == 10.0  # both off 30..40
    assert pub.overlap_s(a, [(45.0, 50.0)]) == 0.0  # the backup carried it
    assert pub.overlap_s(a, []) == 0.0
    p = pub._Push(1, None, None, {}, {})
    p.phase, p.off_since, p.started = "down", 100.0, 90.0
    assert p.outages_until(130.0) == [(100.0, 130.0)]  # still off: counts up to now
    p.phase, p.started = "up", 112.0
    assert p.outages_until(130.0) == [(100.0, 112.0)]  # relaunched at 112: that's when video resumed


def test_stream_keys_never_appear_in_error_text():
    from urpostcore.platforms.http import mask_stream_urls as mask

    yt = "[out#0/flv] Error opening output rtmp://a.rtmp.youtube.com/live2/fs5b-48jw-zqzm: Connection refused"
    assert "fs5b" not in mask(yt) and "rtmp://a.rtmp.youtube.com/live2/•••" in mask(yt)
    fb = "rtmps://live-api-s.facebook.com:443/rtmp/FB-1234-0-AbCdEf?s_bl=1&s_sw=0"
    assert mask(fb) == "rtmps://live-api-s.facebook.com:443/rtmp/•••"
    assert mask("rtmp://custom.example.org/SECRETKEY") == "rtmp://custom.example.org/•••"  # a key right after the host
    assert mask("https://www.youtube.com/watch?v=abc and plain words") == "https://www.youtube.com/watch?v=abc and plain words"


def test_a_failed_start_never_stores_the_stream_key(live, long_video, fast):
    class Leaky(Scripted):
        def output_args(self, target):
            self.runs.append(target)
            return ["-f", "flv", "rtmp://127.0.0.1:9/live2/secret-key-123"]  # refused: ffmpeg prints this address

    entry = setup(live, long_video, Leaky())
    done = run_to_end(live, entry)
    assert "secret-key-123" not in json.dumps(done)  # receipt, destinations, summary
    with live.app.state.session_factory() as db:
        texts = [json.dumps(e.detail) for e in db.scalars(select(AuditEvent))]
    assert not any("secret-key-123" in t for t in texts)  # alerts will be built from these
    assert "secret-key-123" not in live.get("/api/calendar").text
