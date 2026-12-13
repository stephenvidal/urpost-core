import subprocess

from conftest import FFMPEG, needs_ffmpeg, schedule_live
from test_series import channel


def test_practice_cannot_change_the_calendar_or_contact_a_channel(owner):
    url = "/api/operations/practice"
    drill = {"scenario": "drop", "title": "Example", "approver": "Reviewer", "alert_seen": True}
    assert not owner.post(url, json={**drill, "decision": 0}).json()["ok"]
    assert not owner.get(url).json()["history"]
    assert owner.post(url, json={**drill, "decision": 2}).json()["ok"]
    receipt = owner.get(url).json()["history"][0]
    assert receipt["public_sends"] == 0 and "Rejoin" in receipt["decision"]
    assert owner.get("/api/calendar").json() == [] and owner.get("/api/content").json() == []


@needs_ffmpeg
def test_bounded_local_sample_and_handoff_leave_delivery_unchanged(live, tmp_path):
    out = tmp_path / "silent.mp4"
    subprocess.run([FFMPEG, "-loglevel", "error", "-f", "lavfi", "-i", "color=black:s=320x240:d=7",
                    "-f", "lavfi", "-i", "anullsrc", "-c:v", "libx264", "-c:a", "aac", "-shortest", str(out)], check=True)
    entry = schedule_live(live, out, [channel(live)])
    path = f"/api/operations/{entry['id']}"
    report = live.post(path + "/signal").json()
    assert any("quiet" in x for x in report["issues"]) and any("Black" in x for x in report["issues"])
    assert live.post(path + "/handoff", json={"text": "Check the opening with the team"}).status_code == 200
    assert len(live.get(path + "/handoff").json()["notes"]) == 1
    assert live.get("/api/calendar").json()[0]["status"] == "scheduled"
