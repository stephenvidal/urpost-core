"""Plan B downloads. Assemble the approved parts without a new encode and verify the result before serving it.

A plain recording can use a normal file response. A composite lives only in a temporary directory for this
download. Never fall back to the original file on a missing asset, a protected interval or a muxing error.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import shutil
import subprocess
import tempfile
import threading

from . import approved_program, program, service_source
from .broadcast.tools import find_tool, probe_duration
from .config import Settings
from .models import Broadcast, ContentItem, MediaItem, Revision
from .scope import Scope
from .storage import media_path

_CAPACITY = threading.BoundedSemaphore(1)


class Unavailable(ValueError):
    pass


@dataclass
class Kit:
    key: str
    original: MediaItem
    composite: bool
    ready: bool
    parts: list[dict]
    total: float


def inspect(scope: Scope, settings: Settings, c: ContentItem, rev: Revision, bc: Broadcast) -> Kit:
    """Return the evaluated plan for this entry, never a path supplied by a client."""
    media = scope.get(MediaItem, rev.media_id or c.media_id)
    pinned = approved_program.saved(scope, rev)
    if (not media or media.removed_at or not pinned or bc.revision_id != rev.id or bc.media_id != media.id
            or pinned["media_id"] != media.id or (pinned["sha256"] and pinned["sha256"] != media.sha256)):
        raise Unavailable("Check the scheduled video and its approval before downloading.")
    if media.offloaded_at or not media_path(settings.media_dir, media).is_file():
        raise Unavailable("Bring the approved recording back to the server before downloading.")
    rules = service_source.for_recording(scope, media.id, settings, include=rev)
    approved = service_source.Restrictions()
    approved.include(scope, c, rev, settings)
    if rules != approved:
        raise Unavailable("A draft or another service has additional restrictions on this recording. Review them before downloading.")
    key = approved_program.review_key(scope, c, rev, pinned, {"entry": bc.entry_id, "revision": bc.revision_id})
    composite = bool(approved.restricted or pinned["assets"])
    if not composite:
        return Kit(key, media, False, True, [], 0)
    try:
        pl = program.plan(scope.db, settings, scope.org_id, c, rev, media)
    except program.Invalid as e:
        raise Unavailable("Check the approved running order before downloading.") from e
    roles = {part["role"] for part in pl["parts"]}
    if not pl["total"] or not set(pinned["assets"]) <= roles or pinned["start"] is None:
        raise Unavailable("The approved pieces are unavailable. Check What airs before downloading.")
    # The optional automatic lead-in is part of the reviewed programme. An explicit cut is a hard bound.
    if (pinned["choice"]["start_s"] or 0) > pl["start"] + 0.001:
        raise Unavailable("The approved start falls between video keyframes. Check the first visible frame in What airs before exporting.")
    return Kit(key, media, True, all(p["ready"] for p in pl["parts"]), pl["parts"], pl["total"])


def assemble(settings: Settings, kit: Kit) -> tuple[Path, tempfile.TemporaryDirectory]:
    """The caller owns cleanup, including if a newer hide or approval arrives during the copy."""
    if not kit.ready or not kit.composite or not kit.parts:
        raise Unavailable("Prepare the approved pieces first.")
    ffmpeg = find_tool("ffmpeg", settings.ffmpeg)
    if not ffmpeg:
        raise Unavailable("The video tools are unavailable on this server.")
    if not _CAPACITY.acquire(blocking=False):
        raise Unavailable("Another Plan B copy is in progress. Try again shortly.")
    tmp = None
    try:
        base = settings.data_dir / "tmp"
        base.mkdir(exist_ok=True, parents=True)
        # Each main segment comes from the same source file. Reserve once per input, including prepared pieces.
        size = sum(path.stat().st_size for path in {Path(p["file"]) for p in kit.parts})
        if shutil.disk_usage(base).free < size * 1.1 + settings.disk_reserve_mb * 1024 ** 2:
            raise Unavailable("There isn't enough free space to make a copy and keep the broadcast reserve.")
        tmp = tempfile.TemporaryDirectory(prefix="plan-b-", dir=base)
        folder = Path(tmp.name)
        order = program.concat_file(folder, kit.parts)
        result = folder / "service.mp4"
        cmd = [ffmpeg, "-nostdin", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", str(order),
               "-map", "0:v:0", "-map", "0:a:0?", "-map_metadata", "-1", "-map_chapters", "-1",
               "-c", "copy", "-movflags", "+faststart", str(result)]
        subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True, timeout=600)
        actual = probe_duration(find_tool("ffprobe", settings.ffprobe), result)
        if actual is None or abs(kit.total - actual) > 0.5:
            raise Unavailable("The offline copy failed the duration check. Review the running order.")
        return result, tmp
    except (OSError, subprocess.SubprocessError, Unavailable) as err:
        if tmp:
            tmp.cleanup()
        if isinstance(err, Unavailable):
            raise
        raise Unavailable("The protected copy couldn't be made. Run pre-flight and check the files.") from err
    finally:
        _CAPACITY.release()
