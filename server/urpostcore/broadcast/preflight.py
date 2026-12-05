"""Pre-flight checks before a broadcast, so a problem shows up while there's still time to fix it.

They run on their own the day before, an hour before and 15 minutes before (and whenever someone
taps "Run checks now"):

  * ffmpeg is there, the recording is on the server at its recorded size, and it reads end to end;
  * there's disk space;
  * every destination's login works and still points at the right account;
  * the platform event is still there (YouTube: set it up again if it was removed or ended);
  * the stream servers answer;
  * an hour and 15 minutes before: a 15-second test stream into the YouTube event, which stays
    private until go-live, and YouTube confirms it arrived.

Results are kept on the broadcast by stage and become an event, so failures reach Telegram.
"""

from __future__ import annotations

import logging
import shutil
import socket
import subprocess
import time
from datetime import datetime, timedelta
from pathlib import Path
from typing import TYPE_CHECKING, Any
from urllib.parse import urlsplit

from ..models import Broadcast, Channel, MediaItem, as_utc
from ..models import now as utcnow
from ..platforms.http import mask_stream_urls
from ..storage import media_path
from .tools import find_tool, live_problem, probe_codecs

if TYPE_CHECKING:
    from .engine import Broadcaster

log = logging.getLogger("urpostcore.preflight")
STAGES = (("day", timedelta(hours=24)), ("hour", timedelta(minutes=60)), ("final", timedelta(minutes=15)))
TEST_PUSH_S = 15
NO_TEST_PUSH_WITHIN = timedelta(minutes=3)  # never test-stream this close to going live
STAGE_LABEL = {"day": "the day before", "hour": "an hour before", "final": "15 minutes before", "manual": "on request"}


def due_stage(bc: Broadcast, now: datetime) -> str | None:
    """The latest stage whose time has come and that hasn't run yet."""
    left = as_utc(bc.publish_at) - now
    if left <= NO_TEST_PUSH_WITHIN:
        return None
    done = bc.checks or {}
    for stage, lead in reversed(STAGES):
        if left <= lead:
            return None if stage in done else stage
    return None


def _read_through(ffmpeg: str, path: Path) -> tuple[bool, str]:
    """Read every packet of the recording (fast, no decoding): a cut-off or damaged file fails here."""
    try:
        r = subprocess.run([ffmpeg, "-hide_banner", "-nostdin", "-v", "error", "-xerror", "-i", str(path), "-map", "0",
                            "-c", "copy", "-f", "null", "-"], capture_output=True, text=True, timeout=600)
    except subprocess.TimeoutExpired:
        return False, "Reading the file took more than 10 minutes"
    if r.returncode == 0:
        return True, ""
    lines = [ln for ln in (r.stderr or "").splitlines() if ln.strip()]
    return False, mask_stream_urls(lines[-1] if lines else f"ffmpeg exited with code {r.returncode}")[:300]


def _reachable(host: str, port: int) -> bool:
    try:
        with socket.create_connection((host, port), timeout=5):
            return True
    except OSError:
        return False


def _hosts(urls: list[str]) -> list[tuple[str, int]]:
    out = []
    for u in urls:
        parts = urlsplit(u)
        if parts.hostname:
            out.append((parts.hostname, parts.port or (443 if parts.scheme == "rtmps" else 1935)))
    return list(dict.fromkeys(out))


def _test_push(pub: "Broadcaster", ffmpeg: str, media: Path, prov, ch: Channel, secrets: dict[str, Any],
               state: dict[str, Any], target: str) -> tuple[bool, str]:
    cmd = [ffmpeg, "-hide_banner", "-nostdin", "-loglevel", "error", "-re", "-i", str(media), "-t", str(TEST_PUSH_S),
           "-c", "copy", *prov.output_args(target)]
    proc = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    seen: bool | None = None
    deadline = time.monotonic() + TEST_PUSH_S + 25
    while proc.poll() is None and time.monotonic() < deadline:
        time.sleep(3)
        try:
            r = prov.health(ch, secrets, state)
        except Exception:
            r = None
        if r is True:
            seen = True
        elif r is False and seen is None:
            seen = False
    if proc.poll() is None:
        proc.kill()
    err = (proc.stderr.read() or b"").decode(errors="replace") if proc.stderr else ""
    proc.wait()
    if proc.returncode != 0:
        lines = [ln for ln in err.splitlines() if ln.strip()]
        return False, mask_stream_urls(lines[-1] if lines else f"ffmpeg exited with code {proc.returncode}")[:300]
    if seen is True:
        return True, "The platform received it"
    if seen is None:
        return True, "Sent without errors"
    return False, "Sent, but the platform didn't report receiving it"


def run(pub: "Broadcaster", bid: int, stage: str) -> dict[str, Any] | None:
    with pub.sf() as db:
        bc = db.get(Broadcast, bid)
        if bc is None:
            return None
        items: list[dict[str, Any]] = []

        def add(label: str, ok: bool, detail: str = "") -> None:
            items.append({"label": label, "ok": bool(ok), "detail": (detail or "")[:300]})

        ffmpeg = find_tool("ffmpeg", pub.settings.ffmpeg)
        add("ffmpeg is installed on the server", ffmpeg is not None)
        rec = db.get(MediaItem, bc.media_id)
        media = media_path(pub.settings.media_dir, rec) if rec is not None else None
        if media is None or not media.is_file():
            media = None
            add("The recording is on the server", False, "The video file is missing")
        else:
            size = media.stat().st_size
            same = not rec.size or size == rec.size
            add("The recording is on the server", same, "" if same else f"The file is {size:,} bytes; it was {rec.size:,} when it came in")
            problem = live_problem(probe_codecs(find_tool("ffprobe", pub.settings.ffprobe), media))
            add("The recording is H.264 video with AAC audio", not problem, problem)
            if ffmpeg and stage != "final":
                ok, detail = _read_through(ffmpeg, media)
                add("The whole recording reads cleanly", ok, detail)
            try:  # the intro and closing (program.py): made now if they aren't ready yet
                pl = pub._program(db, bc, rec, build=True)
            except Exception as e:  # noqa: BLE001
                pl = None
                add("The intro and closing are ready", False, str(e)[:200])
            for part in (pl or {}).get("parts", []):
                if part["role"] == "blackout":
                    add(f"{part['title']} is ready", part["ready"],
                        "" if part["ready"] else "It couldn't be made, so that stretch would be cut out rather than shown")
                elif part["role"] != "main":
                    add(f"The {part['role']} is ready", part["ready"],
                        "" if part["ready"] else "It couldn't be made to match the recording, so it would be left out")
            if pl and pl["start"] > 0:
                add("The service starts after the intro", True, f"at {int(pl['start'] // 60)}:{int(pl['start'] % 60):02d} of the recording")
        free = shutil.disk_usage(pub.settings.data_dir).free
        add("Enough disk space on the server", free > pub.settings.disk_reserve_mb * 2**20, f"{free / 2**30:.1f} GB free")

        ctx = pub._ctx(db, bc)
        reprimed = False
        for d in pub._destinations(db, bc):
            ch = db.get(Channel, d.channel_id)
            prov = pub.providers.get(ch.provider) if ch else None
            if ch is None or prov is None:
                continue
            secrets = pub.box.open(ch.sealed)
            state = pub._state(d)
            try:
                pub._guard_identity(ch, prov, secrets)
                add(f"{ch.name}: the login works", True)
            except Exception as e:
                add(f"{ch.name}: the login works", False, str(e))
                continue
            event_ok = True
            for item in prov.preflight(ch, secrets, state, ctx):
                add(f"{ch.name}: {item['label']}", item["ok"], item.get("detail", ""))
                if item.get("reprime"):
                    event_ok = False
                    d.status, d.external_id, d.watch_url, d.sealed, d.detail = "pending", None, None, "", {}
                    reprimed = True
            urls = prov.targets(state, state["stream_url"]) if state.get("stream_url") else []
            hosts = _hosts(urls) or list(prov.default_ingest)
            if hosts:
                up = [h for h in hosts if _reachable(*h)]
                add(f"{ch.name}: the stream servers answer", bool(up), f"{len(up)} of {len(hosts)} answered")
            target = prov.test_target(state) if event_ok else None
            if (stage in {"hour", "final", "manual"} and target and ffmpeg and media
                    and as_utc(bc.publish_at) - utcnow() > NO_TEST_PUSH_WITHIN):
                ok, detail = _test_push(pub, ffmpeg, media, prov, ch, secrets, state, target)
                add(f"{ch.name}: a {TEST_PUSH_S}-second test stream got through", ok, detail)

        ok = all(i["ok"] for i in items)
        bc = db.get(Broadcast, bid)
        if reprimed and bc.status == "primed":
            bc.status = "scheduled"  # the clock sets the missing event up again within a minute
        result = {"at": utcnow().isoformat(), "ok": ok, "items": items}
        bc.checks = {**(bc.checks or {}), stage: result}
        pub._emit(db, bc, "broadcast.checks", {"stage": stage, "ok": ok,
                                                  "failed": [f"{i['label']}{': ' + i['detail'] if i['detail'] else ''}"
                                                          for i in items if not i["ok"]][:6]})
        db.commit()
        log.info("pre-flight %s for broadcast %s: %s", stage, bid, "ok" if ok else "problems")
        return result
