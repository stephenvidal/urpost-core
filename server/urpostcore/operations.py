"""Read-only recording diagnostics and the no-send drills. Never operates a live destination."""
from __future__ import annotations

import re
import shutil
import subprocess
import threading

from .broadcast.tools import find_tool
from .models import as_utc, now
from .storage import media_path

PROBE = threading.Lock()
SCENARIOS = {
    "first": ("First service", "The sample is ready. Where should it go?",
              ["Open a public event", "Use the private simulator", "Send a real channel test"], 1,
              "The practice receipt stays inside the church workspace."),
    "drop": ("One channel drops", "The main channel is healthy. The other channel stopped after a drop.",
             ["Restart both channels", "End the service", "Rejoin the stopped channel at the service clock"], 2,
             "Only the stopped destination rejoins. The healthy channel keeps its position."),
    "heartbeat": ("Stale heartbeat", "The last channel update is 90 seconds old.",
                  ["Verify playback and refresh the status", "Assume the stream ended", "Create another event"], 0,
                  "Stale information alone cannot confirm an outage. Check the existing event before acting."),
    "comments": ("Comment reader unavailable", "Video is playing. New comments are unavailable in the control room.",
                 ["Start a second stream", "Read comments on the channel and check reader access", "Post an automatic reply"], 1,
                 "A failed comments reader does not interrupt the broadcast. A person answers viewers."),
    "recording": ("Failed recording", "The scheduled recording has no playable video.",
                  ["Approve the newest upload blindly", "Keep the date and ignore the failure", "Choose a replacement and recheck timing before approval"], 2,
                  "A replacement needs its own review, including any cuts or hidden sections."),
    "quiet": ("Unexpected silence", "The sample has ten seconds without audible speech.",
              ["Check the source and the audience feed for an intentional pause", "Stop all channels", "Mark the service delivered"], 0,
              "Quiet passages can be intentional. Check both the recording and what viewers hear."),
    "black": ("Missing picture", "Audio continues while the sampled picture stays black.",
              ["Publish another copy", "Compare the programme and viewer feed, then open Plan B if needed", "Ignore the picture"], 1,
              "Check whether a planned cover is active before intervening."),
    "handoff": ("Change of operator", "A teammate is taking over during recovery.",
                ["Send the stream key in chat", "Reset the service", "Log the position, affected channel and next check"], 2,
                "Share evidence and the next action. Keep sign-ins and audience information private."),
}


def location(b, at):
    """Map the on-air clock onto the main source. Skip intentional covers, intro and closing."""
    t = max(0, (at - as_utc(b.started_at)).total_seconds()) if b.status == "live" and b.started_at else 0
    order = (b.receipt or {}).get("program", {})
    for part in order.get("parts", []):
        seconds = part.get("seconds") or 0
        if t < seconds:
            if part["role"] != "main":
                return None
            return round(float(part.get("inpoint") or 0) + t, 2), min(12.0, seconds-t)
        t -= seconds
    if order.get("parts"):
        return None
    return round(t, 2), 12.0


def inspect_media(settings, media, start, seconds):
    path = media_path(settings.media_dir, media) if media else None
    if not path or not path.is_file() or media.removed_at or media.offloaded_at:
        return ["Source file unavailable"]
    ffmpeg = find_tool("ffmpeg", settings.ffmpeg)
    if not ffmpeg:
        return ["Recording checks unavailable"]
    args = [ffmpeg, "-loglevel", "info", "-hide_banner", "-nostdin", "-nostats", "-threads", "1",
            "-filter_threads", "1", "-ss", str(start), "-t", str(seconds), "-i", str(path),
            "-map", "0:v:0?", "-map", "0:a:0?", "-vf", "fps=3,scale=160:-2,blackdetect=d=5:pix_th=0.08",
            "-af", "silencedetect=n=-47dB:d=5", "-f", "null", "-"]
    if shutil.which("nice"):
        args = ["nice", "-n", "15", *args]
    try:
        result = subprocess.run(args, capture_output=True, timeout=10, text=True, errors="replace")
    except (OSError, subprocess.TimeoutExpired):
        return ["Source sample timed out"]
    text = result.stderr
    if result.returncode or "Output file is empty" in text:
        return ["Cannot read this part of the recording"]
    issues = []
    if not re.search(r"Stream #0:\d+[^\n]*: Video:", text):
        issues.append("No video stream")
    elif "black_start:" in text:
        issues.append("Black picture for at least 5 seconds")
    if not re.search(r"Stream #0:\d+[^\n]*: Audio:", text):
        issues.append("No audio stream")
    elif "silence_start:" in text:
        issues.append("Very quiet audio for at least 5 seconds")
    return issues


def diagnose(settings, b, media):
    at = now()
    position = location(b, at)
    if not position or position[1] < 5:
        return {"at": at.isoformat(), "issues": [], "skipped": True, "start": None}
    start, duration = position
    issues = inspect_media(settings, media, start, duration)
    return {"at": at.isoformat(), "issues": issues, "start": start, "skipped": False}
