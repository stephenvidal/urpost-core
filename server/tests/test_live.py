"""The control room: one read of what is on air, stop and rejoin one destination, and an honest receipt."""

import time

import pytest

from conftest import broadcast_done, needs_ffmpeg, schedule_live, wait_until
from test_reliability import Scripted, fast  # noqa: F401 - fast is a fixture

pytestmark = needs_ffmpeg


def two(c, video, prov):
    a = c.post("/api/channels", json={"provider": "test", "name": "Alpha"}).json()
    b = c.post("/api/channels", json={"provider": "test", "name": "Beta"}).json()
    c.app.state.broadcaster.providers["test"] = prov
    return schedule_live(c, video, [a["id"], b["id"]], title="Sunday"), a, b


def room(c):
    return c.get("/api/live").json()["broadcast"]


def phases(c):
    return {d["channel"]: d["phase"] for d in room(c)["destinations"]}


def test_nothing_on_air_shows_nothing(live):
    assert live.get("/api/live").json() == {"broadcast": None}


def test_stop_one_destination_and_rejoin_it_at_the_clock(live, long_video, fast):
    entry, a, b = two(live, long_video, Scripted())
    assert live.app.state.broadcaster.start(entry["bid"])
    wait_until(lambda: (room(live) or {}).get("status") == "live" and phases(live).get("Alpha") == "up", 20)
    r = live.post(f"/api/live/{entry['id']}/destinations/{a['id']}/stop")
    assert r.status_code == 200, r.text
    wait_until(lambda: phases(live).get("Alpha") == "stopped", 15)
    cur = room(live)
    assert cur["title"] == "Sunday" and cur["can_control"]
    alpha = next(d for d in cur["destinations"] if d["channel"] == "Alpha")
    assert alpha["can_rejoin"] and not alpha["can_stop"]
    assert phases(live)["Beta"] in {"up", "down"}  # the other keeps going
    assert any("Alpha stopped by" in x["text"] for x in cur["log"])
    assert live.post(f"/api/live/{entry['id']}/destinations/{a['id']}/rejoin").status_code == 200
    wait_until(lambda: phases(live).get("Alpha") == "up", 15)
    done = broadcast_done(live, entry["id"])
    outs = done["receipt"]["destinations"]
    assert outs["Alpha"]["status"] == "ended" and outs["Beta"]["status"] == "ended", outs
    assert room(live)["ended"] and room(live)["log"][0]["text"].startswith("Ended")


def test_a_destination_stopped_to_the_end_is_ended_not_failed(live, long_video, fast):
    entry, a, b = two(live, long_video, Scripted())
    assert live.app.state.broadcaster.start(entry["bid"])
    wait_until(lambda: phases(live).get("Alpha") == "up", 20)
    assert live.post(f"/api/live/{entry['id']}/destinations/{a['id']}/stop").status_code == 200
    done = broadcast_done(live, entry["id"])
    out = done["receipt"]["destinations"]["Alpha"]
    assert out["status"] == "ended" and "Stopped by a person" in out["summary"], out
    assert done["receipt"]["destinations"]["Beta"]["status"] == "ended"


def test_stop_refuses_what_is_not_running(live, long_video, fast):
    entry, a, b = two(live, long_video, Scripted())
    assert live.post(f"/api/live/{entry['id']}/destinations/{a['id']}/stop").status_code == 404  # nothing set up yet
    assert live.app.state.broadcaster.start(entry["bid"])
    broadcast_done(live, entry["id"])
    assert live.post(f"/api/live/{entry['id']}/destinations/{a['id']}/stop").status_code == 409  # over
