"""Intro and closing: the church's own pieces played around every live service, without re-making the service video.

Stephen's plan (Dec 2, 2026): Settings holds an Intro slot and a Closing slot. Each takes a video or a picture (a picture
stays up for `seconds`, 10 unless changed). At stream time the broadcaster plays them back to back: intro, the service
(the recording or its approved cinematic version), closing. Nothing is re-rendered:

  * the service file itself is never touched. ffmpeg's concat demuxer plays the pieces in order with `-c copy`, and its
    `auto_convert` puts each file's own H.264 parameter sets in front of its first keyframe, so a decoder switches
    cleanly from one piece to the next (checked here with a main file from another encoder profile);
  * only the short intro and closing are encoded once, to the service file's size, frame rate and sound, and kept in a
    cache (`<data>/tmp/bumpers/<org>/`). A picture becomes a still video of its length with silence under it.

Every service has a choice (`content_items.program`, additive; unset follows the church's default):
  intro    "own"  keep the intro already in the recording (the default; nothing is cut and the intro slot is not
                  played, so a live service never shows two intros)
           "slot" replace it with the intro slot: the service starts at `start_s`, where the message begins
  start_s  where the service starts after the intro slot. Unset uses the suggestion: the end of the recording's own intro
           as the cinematic add-on found it in the picture, else 1 s before the first words of the transcript. The start
           is moved back to the keyframe at or before it, so the first words are never cut off. Without a start and
           without a suggestion the recording plays from its first second (two intros rather than a cut message).
  closing  show the closing slot after the service (default true when a closing is set)

What airs is fixed when the broadcast starts and saved on the receipt (`receipt.program`), so a restart mid-service
picks up the same running order. An intro or closing that couldn't be prepared in time is left out and the receipt says
so. A missing intro cannot restore material before the start an Admin approved."""

from __future__ import annotations

import hashlib
import json
import logging
import os
import subprocess
import time
import uuid
from fractions import Fraction
from pathlib import Path
from typing import Any

from sqlalchemy.orm import Session

from . import blackout
from .broadcast.tools import find_tool, probe_duration
from .config import Settings
from .models import ContentItem, MediaItem, Revision, ServerState
from .storage import media_path

log = logging.getLogger(__name__)

ROLES = ("intro", "closing")
CHOICES = ("own", "slot")
DEFAULT_SECONDS = 10.0
MIN_SECONDS, MAX_SECONDS = 2.0, 120.0
MAX_SLOT_VIDEO_S = 15 * 60          # an intro or closing video longer than this is refused
LEAD_IN_S = 1.0                      # the suggestion starts this long before the first words
CACHE_DAYS = 30
SOUND_EXT = {"mp3", "m4a", "wav", "aac", "flac", "ogg", "opus", "wma"}
DEFAULTS = {"intro": {"media_id": None, "seconds": DEFAULT_SECONDS},
            "closing": {"media_id": None, "seconds": DEFAULT_SECONDS}, "intro_default": "own"}


class Invalid(ValueError):
    pass


# ---- The church's slots ---------------------------------------------------------------------------------------
def _key(org_id: int) -> str:
    return f"program:{org_id}"


def _secs(v: Any) -> float:
    return float(v) if isinstance(v, (int, float)) and MIN_SECONDS <= v <= MAX_SECONDS else DEFAULT_SECONDS


def get_settings(db: Session, org_id: int) -> dict:
    row = db.get(ServerState, _key(org_id))
    v = (row.value if row else None) or {}
    out: dict[str, Any] = {}
    for role in ROLES:
        s = v.get(role) if isinstance(v.get(role), dict) else {}
        mid = s.get("media_id")
        out[role] = {"media_id": mid if isinstance(mid, int) else None, "seconds": _secs(s.get("seconds"))}
    out["intro_default"] = v.get("intro_default") if v.get("intro_default") in CHOICES else "own"
    return out


def is_image(m: MediaItem) -> bool:
    return m.kind == "image" or (m.content_type or "").startswith("image/")


def is_sound(m: MediaItem) -> bool:
    return (m.content_type or "").startswith("audio/") or m.filename.lower().rsplit(".", 1)[-1] in SOUND_EXT


def usable(db: Session, settings: Settings, org_id: int, media_id: int | None) -> MediaItem | None:
    """The slot's file when it can still be played: in this organization, not removed, on the server."""
    if not media_id:
        return None
    m = db.get(MediaItem, media_id)
    if m is None or m.org_id != org_id or m.removed_at is not None or getattr(m, "offloaded_at", None):
        return None
    return m if media_path(settings.media_dir, m).is_file() else None


def check_slot_file(db: Session, settings: Settings, org_id: int, media_id: int) -> MediaItem:
    m = db.get(MediaItem, media_id)
    if m is None or m.org_id != org_id or m.removed_at is not None:
        raise Invalid("That file isn't in the library")
    if m.parent_id is not None and not is_image(m):
        raise Invalid("Choose a video or picture of its own, not a transcript or caption file")
    if is_sound(m):
        raise Invalid("A sound file has no picture. Choose a video or a picture")
    if not (is_image(m) or m.kind in {"recording", "clip"} or (m.content_type or "").startswith("video/")):
        raise Invalid("Choose a video or a picture")
    path = media_path(settings.media_dir, m)
    if getattr(m, "offloaded_at", None) or not path.is_file():
        raise Invalid("That file isn't on the server (it may be on the NAS). Bring it back first")
    info = probe(settings, path)
    if not info.get("video"):
        raise Invalid("That file can't be read as a video or picture. Try a PNG, JPEG or MP4")
    if not is_image(m):
        d = probe_duration(find_tool("ffprobe", settings.ffprobe), path) or 0
        if d > MAX_SLOT_VIDEO_S:
            raise Invalid("An intro or closing video can be up to 15 minutes long")
    return m


def save_settings(db: Session, settings: Settings, org_id: int, changes: dict) -> dict:
    cur = get_settings(db, org_id)
    for role in ROLES:
        if f"{role}_media_id" in changes:
            mid = changes[f"{role}_media_id"]
            cur[role]["media_id"] = check_slot_file(db, settings, org_id, int(mid)).id if mid else None
        if f"{role}_seconds" in changes and changes[f"{role}_seconds"] is not None:
            s = changes[f"{role}_seconds"]
            if not (isinstance(s, (int, float)) and MIN_SECONDS <= s <= MAX_SECONDS):
                raise Invalid(f"A picture stays up between {MIN_SECONDS:g} and {MAX_SECONDS:g} seconds")
            cur[role]["seconds"] = float(s)
    if changes.get("intro_default") is not None:
        if changes["intro_default"] not in CHOICES:
            raise Invalid("New services either keep the recording's intro or use the intro slot")
        cur["intro_default"] = changes["intro_default"]
    row = db.get(ServerState, _key(org_id))
    if row is None:
        db.add(ServerState(key=_key(org_id), value=cur))
    else:
        row.value = json.loads(json.dumps(cur))
    return cur


def uses(db: Session, org_id: int, media_id: int) -> str | None:
    s = get_settings(db, org_id)
    for role, words in (("intro", "The intro slot uses this file"), ("closing", "The closing slot uses this file")):
        if s[role]["media_id"] == media_id:
            return words
    return None


# ---- One service's choice -------------------------------------------------------------------------------------
# Since Phase 2 (Dec 9, 2026) the choice is part of each revision (airs.py) and needs approval like the words; the
# item's old `program` column is only read for revisions written before then.
def choice(s: dict, v: dict | None) -> dict:
    """The intro and closing choice of an `airs` value (airs.clean), with the church's default filled in."""
    v = v or {}
    intro = v.get("intro") if v.get("intro") in CHOICES else s["intro_default"]
    start = v.get("start_s")
    end = v.get("end_s")
    return {"intro": intro, "start_s": float(start) if isinstance(start, (int, float)) and start >= 0 else None,
            "end_s": float(end) if isinstance(end, (int, float)) and end > 0 else None,
            "closing": v.get("closing") is not False, "own": any(v.get(k) is not None for k in ("intro", "start_s", "end_s", "closing"))}


def _transcript(db: Session, settings: Settings, content: ContentItem, media_id: int | None = None) -> list[dict]:
    """The service recording's transcript lines ({start, end, text}), or [] without one."""
    if not content.media_id:
        return []
    from .postplan import source_media
    from .scope import Scope
    scope = Scope(db, content.org_id)
    mid = source_media(scope, media_id or content.media_id)
    rows = scope.all(MediaItem, MediaItem.parent_id == mid, MediaItem.filename == "transcript.json",
                     MediaItem.removed_at.is_(None), order_by=MediaItem.id)
    if not rows:
        return []
    try:
        doc = json.loads(media_path(settings.media_dir, rows[-1]).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    out = []
    for seg in doc.get("segments") or []:
        text = (seg.get("text") or "").strip()
        if text and isinstance(seg.get("start"), (int, float)):
            out.append({"start": float(seg["start"]), "end": float(seg.get("end") or seg["start"]), "text": text})
    return out


def suggest(db: Session, settings: Settings, content: ContentItem, rev_data: dict | None, *, media_id: int | None = None) -> dict:
    """Where the service most likely begins after its own intro, and why. The picture-based end of the intro (found by
    the cinematic add-on) wins; otherwise the first words heard, less a second of lead-in."""
    lines = _transcript(db, settings, content, media_id)
    intro = ((rev_data or {}).get("cinematic") or {}).get("intro") or {}
    end = intro.get("end") if isinstance(intro, dict) else None
    if isinstance(end, (int, float)) and end > 0:
        return {"at": round(float(end), 2), "how": "picture", "lines": lines}
    if lines:
        return {"at": round(max(0.0, lines[0]["start"] - LEAD_IN_S), 2), "how": "words", "lines": lines}
    return {"at": None, "how": None, "lines": lines}


# ---- Probing and preparing --------------------------------------------------------------------------------------
def probe(settings: Settings, path: Path) -> dict:
    """{video: {width, height, fps, pix_fmt}, audio: {rate, channels}} of a file (either may be None)."""
    ffprobe = find_tool("ffprobe", settings.ffprobe)
    if not ffprobe or not path.is_file():
        return {}
    try:
        r = subprocess.run([ffprobe, "-v", "error", "-show_entries",
                            "stream=codec_type,width,height,r_frame_rate,avg_frame_rate,pix_fmt,sample_rate,channels",
                            "-of", "json", str(path)], capture_output=True, text=True, timeout=60)
        streams = json.loads(r.stdout or "{}").get("streams", [])
    except (subprocess.TimeoutExpired, ValueError, OSError):
        return {}
    out: dict[str, Any] = {"video": None, "audio": None}
    for s in streams:
        if s.get("codec_type") == "video" and out["video"] is None and s.get("width"):
            fps = s.get("avg_frame_rate") if s.get("avg_frame_rate") not in (None, "0/0") else s.get("r_frame_rate")
            try:
                f = Fraction(fps or "30")
                f = f if 5 <= f <= 120 else Fraction(30)
            except (ValueError, ZeroDivisionError):
                f = Fraction(30)
            out["video"] = {"width": int(s["width"]), "height": int(s["height"]), "fps": f"{f.numerator}/{f.denominator}",
                            "pix_fmt": s.get("pix_fmt") or "yuv420p"}
        elif s.get("codec_type") == "audio" and out["audio"] is None:
            out["audio"] = {"rate": int(s.get("sample_rate") or 48000), "channels": int(s.get("channels") or 2)}
    return out


def keyframe_before(settings: Settings, path: Path, at: float) -> float | None:
    """The time of the last keyframe at or before `at`, or None when none is found within a minute before it."""
    ffprobe = find_tool("ffprobe", settings.ffprobe)
    if not ffprobe or at <= 0:
        return 0.0 if at <= 0 else None
    for back in (15, 60):
        try:
            r = subprocess.run([ffprobe, "-v", "error", "-select_streams", "v:0", "-skip_frame", "nokey",
                                "-read_intervals", f"{max(0.0, at - back):.3f}%{at + 0.5:.3f}",
                                "-show_entries", "frame=pts_time,best_effort_timestamp_time", "-of", "csv=p=0", str(path)],
                               capture_output=True, text=True, timeout=60)
        except (subprocess.TimeoutExpired, OSError):
            return None
        times = []
        for line in r.stdout.splitlines():
            for cell in line.split(","):
                try:
                    times.append(float(cell))
                    break
                except ValueError:
                    continue
        fit = [t for t in times if t <= at + 0.01]
        if fit:
            return max(0.0, max(fit))
    return None


def _cache_dir(settings: Settings, org_id: int) -> Path:
    return settings.data_dir / "tmp" / "bumpers" / str(org_id)


def _cache_key(slot: MediaItem, seconds: float, sig: dict) -> str:
    raw = json.dumps({"m": slot.id, "sha": slot.sha256 or slot.size, "s": seconds if is_image(slot) else None, "sig": sig, "v": 1}, sort_keys=True)
    return hashlib.sha256(raw.encode()).hexdigest()[:20]


def _encode_cmd(ffmpeg: str, src: Path, image: bool, seconds: float, sig: dict, has_audio: bool, out: Path) -> list[str]:
    v, a = sig["video"], sig.get("audio")
    w, h, fps = v["width"], v["height"], v["fps"]
    gop = max(1, round(float(Fraction(fps)) * 2))
    vf = (f"scale={w}:{h}:force_original_aspect_ratio=decrease,pad={w}:{h}:(ow-iw)/2:(oh-ih)/2:color=black,"
          f"setsar=1,fps={fps},format=yuv420p")
    cmd = [ffmpeg, "-hide_banner", "-nostdin", "-loglevel", "error", "-y"]
    if image:
        cmd += ["-loop", "1", "-framerate", fps, "-t", f"{seconds:.3f}", "-i", str(src)]
    else:
        cmd += ["-i", str(src)]
    silent = a is not None and (image or not has_audio)
    if silent:
        layout = "mono" if a["channels"] == 1 else "stereo"
        cmd += ["-f", "lavfi", "-i", f"anullsrc=r={a['rate']}:cl={layout}"]
    cmd += ["-map", "0:v:0"]
    if a is not None:
        cmd += ["-map", "1:a:0" if silent else "0:a:0"]
    cmd += ["-vf", vf, "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-maxrate", "8M", "-bufsize", "16M",
            "-profile:v", "high", "-pix_fmt", "yuv420p", "-g", str(gop)]
    if image:
        cmd += ["-tune", "stillimage"]
    if a is not None:
        cmd += ["-c:a", "aac", "-b:a", "160k", "-ar", str(a["rate"]), "-ac", str(a["channels"])]
        if silent:
            cmd += ["-shortest"]
    else:
        cmd += ["-an"]
    return cmd + ["-movflags", "+faststart", "-f", "mp4", str(out)]


def bumper(settings: Settings, org_id: int, slot: MediaItem, seconds: float, sig: dict, build: bool) -> Path | None:
    """The slot's file made to match the service file (same size, frame rate and sound), from the cache, or made now
    when `build`. None when it isn't ready (or couldn't be made)."""
    if not sig.get("video"):
        return None
    folder = _cache_dir(settings, org_id)
    out = folder / f"{_cache_key(slot, seconds, sig)}.mp4"
    if out.is_file() and out.stat().st_size > 0:
        try:
            os.utime(out)
        except OSError:
            pass
        return out
    if not build:
        return None
    ffmpeg = find_tool("ffmpeg", settings.ffmpeg)
    src = media_path(settings.media_dir, slot)
    if not ffmpeg or not src.is_file():
        return None
    folder.mkdir(parents=True, exist_ok=True)
    # A unique temp name per attempt. The request thread and the background prepper can build the same piece at the
    # same time; with one shared ".part" path both encoders write one file and a half-written MP4 replaces the good
    # one (readers then see "Invalid mvhd time scale" and the piece is dropped from the air).
    part = out.with_name(f"{out.stem}.part-{os.getpid()}-{uuid.uuid4().hex[:8]}.mp4")
    image = is_image(slot)
    has_audio = bool(probe(settings, src).get("audio")) if not image else False
    length = seconds if image else (probe_duration(find_tool("ffprobe", settings.ffprobe), src) or 60)
    try:
        r = subprocess.run(_encode_cmd(ffmpeg, src, image, seconds, sig, has_audio, part), capture_output=True,
                           timeout=int(length * 6 + 120), preexec_fn=_nice if os.name == "posix" else None)
    except (subprocess.TimeoutExpired, OSError) as e:
        log.warning("intro/closing %s couldn't be prepared: %s", slot.id, e)
        part.unlink(missing_ok=True)
        return None
    if r.returncode != 0 or not part.is_file():
        log.warning("intro/closing %s couldn't be prepared: %s", slot.id, (r.stderr or b"").decode(errors="replace")[-300:])
        part.unlink(missing_ok=True)
        return None
    part.replace(out)
    _sweep(folder)
    return out


def _nice() -> None:  # pragma: no cover - runs in the child
    try:
        os.nice(10)  # a live push on the 1-vCPU VPS comes first
    except OSError:
        pass


def _sweep(folder: Path) -> None:
    cutoff = time.time() - CACHE_DAYS * 86400
    for f in folder.glob("*.mp4"):
        try:
            if f.stat().st_mtime < cutoff:
                f.unlink()
        except OSError:
            continue


# ---- The running order ------------------------------------------------------------------------------------------
def plan(db: Session, settings: Settings, org_id: int, content: ContentItem | None, rev: "Revision | None", main: MediaItem,
         build: bool = False, air: bool = False) -> dict:
    """What plays, in order: [{role, media_id, file, inpoint, seconds, ready}], the total and plain-words notes.

    `build` makes missing intro/closing files now (slow: the prime and pre-flight threads do it). `air` is the running
    order that actually goes out. An unavailable piece is omitted without undoing approved trims."""
    from . import airs, approved_program
    from .scope import Scope

    scope = Scope(db, org_id)
    main_path = media_path(settings.media_dir, main)
    main_s = probe_duration(find_tool("ffprobe", settings.ffprobe), main_path) or 0.0
    pinned = approved_program.saved(scope, rev)
    snapshot = pinned or (approved_program.resolve(scope, settings, content, rev, duration=main_s) if content and rev else None)
    if snapshot:
        if snapshot["media_id"] != main.id or (snapshot["sha256"] and snapshot["sha256"] != main.sha256):
            raise Invalid("This file no longer matches the service approved for broadcast")
        s = {role: snapshot["assets"].get(role, {"media_id": None}) for role in ROLES}
        s["intro_default"] = snapshot["intro_default"]
        ch = snapshot["choice"]
    else:
        s = get_settings(db, org_id)
        ch = choice(s, airs.of(content, rev, s["intro_default"]))
    hidden = airs.on_air(db, org_id, content, rev, s["intro_default"],
                         blackouts=snapshot.get("blackouts") if snapshot else None)
    if air and not main_s and (hidden or ch["start_s"] or ch["end_s"]):
        raise Invalid("Unable to verify the protected running order")
    end = min(main_s, ch["end_s"]) if ch["end_s"] and main_s else main_s
    sig = probe(settings, main_path) if (ch["intro"] == "slot" or ch["closing"] or hidden) else {}
    notes: list[str] = []
    parts: list[dict] = []

    def piece(role: str) -> dict | None:
        slot = usable(db, settings, org_id, s[role]["media_id"])
        expected_hash = snapshot["hashes"].get(str(slot.id)) if slot and snapshot else None
        if slot is None or (expected_hash and expected_hash != slot.sha256):
            if s[role]["media_id"]:
                notes.append(f"The {role} file is missing from the library, so it was left out.")
            return None
        f = bumper(settings, org_id, slot, s[role]["seconds"], sig, build)
        if f is not None:
            secs = probe_duration(find_tool("ffprobe", settings.ffprobe), f) or s[role]["seconds"]
        else:
            secs = s[role]["seconds"] if is_image(slot) else (probe_duration(find_tool("ffprobe", settings.ffprobe), media_path(settings.media_dir, slot)) or 0.0)
        p = {"role": role, "media_id": slot.id, "title": slot.title, "image": is_image(slot), "file": str(f) if f else None,
             "inpoint": 0.0, "seconds": round(secs, 3), "ready": f is not None}
        if air and f is None:
            notes.append(f"The {role} wasn't ready in time, so it was left out.")
            return None
        return p

    want = snapshot["wanted"] if snapshot else ch["start_s"]
    if ch["intro"] == "slot":
        intro = piece("intro") if s["intro"]["media_id"] else None
        if intro is None and not s["intro"]["media_id"]:
            notes.append("No intro was chosen in Settings, so the recording keeps its own intro.")
        if intro is not None:
            parts.append(intro)
            if want is None:
                notes.append("Where the message starts isn't known yet, so the recording plays from its first second.")
        elif snapshot is None:
            want = None
    start = snapshot["start"] if snapshot else (keyframe_before(settings, main_path, min(want, max(0.0, end - 1))) if want else 0.0)
    if start is None:
        if air and want:
            raise Invalid("The approved starting point couldn't be verified")
        notes.append("No clean cut point was found before the start. Review the first seconds of the recording.")
        start = 0.0
    main_part = {"role": "main", "media_id": main.id, "title": main.title, "image": False, "file": str(main_path),
                 "inpoint": round(start, 3), "seconds": round(max(0.0, end - start), 3), "ready": main_path.is_file()}
    if end < main_s - 0.05:
        main_part["outpoint"] = round(end, 6)
    # Blackouts (blackout.py) split the service around each hidden stretch.
    presets = dict(snapshot["presets"]) if snapshot else None
    for key, card in (presets or {}).items():
        if not card.get("media_id"):
            continue
        asset = scope.get(MediaItem, card["media_id"])
        expected = snapshot["hashes"].get(str(card["media_id"]))
        if not asset or asset.removed_at or (expected and asset.sha256 != expected):
            presets[key] = blackout.DEFAULT_PRESET
            notes.append("An approved cover picture was unavailable. Its hidden section uses silent black.")
    parts.extend(blackout.split(db, settings, org_id, hidden, main, main_part, end, sig, build, air, notes, presets))
    if ch["closing"] and s["closing"]["media_id"]:
        closing = piece("closing")
        if closing is not None:
            parts.append(closing)
    return {"parts": parts, "total": round(sum(p["seconds"] for p in parts), 3), "start": round(start, 3),
            "choice": ch, "notes": notes, "snapshot": snapshot, "presets": presets, "pinned": bool(pinned),
            "plain": len(parts) == 1 and parts[0]["role"] == "main" and not hidden and start == 0 and end >= main_s - 0.05,
            "duration": round(main_s, 3), "end": round(end, 3), "hidden": hidden}


def concat_file(folder: Path, parts: list[dict]) -> Path:
    """An ffconcat list for the running order (absolute paths; the service file starts at its inpoint)."""
    folder.mkdir(parents=True, exist_ok=True)
    lines = ["ffconcat version 1.0"]
    for p in parts:
        path = str(Path(p["file"]).resolve()).replace("'", "'\\''")
        lines.append(f"file '{path}'")
        if p.get("inpoint"):
            lines.append(f"inpoint {float(p['inpoint']):.6f}")
        if p.get("outpoint"):
            lines.append(f"outpoint {float(p['outpoint']):.6f}")
        if p.get("seconds"):
            # Without each piece's length the demuxer can't seek (a reconnect or late join mid-service then started
            # from the top: "could not seek to position", found on a real 46-minute recording Dec 5, 2026).
            lines.append(f"duration {float(p['seconds']):.6f}")
    out = folder / "program.ffconcat"
    out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return out


def for_receipt(pl: dict) -> dict:
    keep = ("role", "media_id", "title", "image", "file", "inpoint", "outpoint", "seconds", "windows")
    return {"parts": [{k: p[k] for k in keep if k in p} for p in pl["parts"]],
            "total": pl["total"], "start": pl["start"], "notes": pl["notes"], "intro": pl["choice"]["intro"]}
