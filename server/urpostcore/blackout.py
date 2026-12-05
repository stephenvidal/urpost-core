"""Blackouts: parts of a live service hidden on air, without touching the service video.

Stephen (Dec 5, 2026): a service recorded the week before showed something that must not go out. He needs to
fade the picture to black (and mute the sound) over one or more time ranges of a scheduled service, added or changed
any time before it airs, like an overlay on top of the video. Presets in Settings say how a blackout looks.

How it airs, with nothing re-made but the hidden stretch:
  * each blackout is a range of the video that airs (`content_items.blackouts`, additive: [{id, start_s, end_s,
    preset}]). It changes no revision and needs no approval, like the intro and closing choice: it only hides;
  * the running order (program.py) splits the service file around each range: the file up to the keyframe at or before
    the fade starts, a short piece that covers the range, then the file from the first keyframe after the fade ends.
    The pieces are joined by the concat demuxer with `-c copy` exactly like the intro and closing;
  * only the short piece is encoded, once, ahead of time (when a blackout is saved, at each pre-flight and while the
    broadcast is primed) and kept in a cache. Inside it the preset's card (black, or a picture, with an optional
    message) fades in over the picture so it is fully up at the range's start and fades out after its end, and the
    sound is silent for the whole range when the preset mutes it;
  * nothing is encoded at go-live. A piece that isn't ready by then is never replaced by the original picture: that
    stretch (keyframe to keyframe) is cut out instead and the receipt says so.

A preset: {id, name, fade_s 0-3, look black|picture, media_id (a library picture), mute, message (up to 120 chars)}.
The church's presets live in ServerState `blackout:<org>`; "Fade to black" (half a second, black, muted) is always
there unless changed."""

from __future__ import annotations

import hashlib
import json
import logging
import os
import subprocess
import uuid
from fractions import Fraction
from pathlib import Path
from typing import Any

from sqlalchemy.orm import Session

from .broadcast.tools import find_tool
from .config import Settings
from .models import ContentItem, MediaItem, ServerState
from .storage import media_path

log = logging.getLogger(__name__)

LOOKS = ("black", "picture")
MAX_PRESETS = 12
MAX_BLACKOUTS = 20
MIN_LENGTH_S = 1.0
MAX_LENGTH_S = 60 * 60
MAX_FADE_S = 3.0
MAX_MESSAGE = 120
DEFAULT_ID = "fade"
DEFAULT_PRESET = {"id": DEFAULT_ID, "name": "Fade to black", "fade_s": 0.5, "look": "black", "media_id": None,
                  "mute": True, "message": ""}
LEAD_S = 0.05  # the card is fully up this long before the range starts (a frame or two at 25 to 60 fps)
VERSION = 1  # bump when the piece's encoding changes, so old cached pieces are made again


class Invalid(ValueError):
    pass


# ---- The church's presets ----------------------------------------------------------------------------------------
def _key(org_id: int) -> str:
    return f"blackout:{org_id}"


def _clean_preset(p: dict) -> dict:
    fade = p.get("fade_s")
    return {"id": str(p.get("id") or "")[:40], "name": str(p.get("name") or "").strip()[:60],
            "fade_s": float(fade) if isinstance(fade, (int, float)) and 0 <= fade <= MAX_FADE_S else 0.5,
            "look": p.get("look") if p.get("look") in LOOKS else "black",
            "media_id": p.get("media_id") if isinstance(p.get("media_id"), int) else None,
            "mute": p.get("mute") is not False, "message": str(p.get("message") or "").strip()[:MAX_MESSAGE]}


def get_settings(db: Session, org_id: int) -> dict:
    row = db.get(ServerState, _key(org_id))
    v = (row.value if row else None) or {}
    presets = [_clean_preset(p) for p in (v.get("presets") or []) if isinstance(p, dict) and p.get("id")]
    if not presets:
        presets = [dict(DEFAULT_PRESET)]
    default = v.get("default") if any(p["id"] == v.get("default") for p in presets) else presets[0]["id"]
    return {"presets": presets, "default": default}


def preset(s: dict, pid: str | None) -> dict:
    return next((p for p in s["presets"] if p["id"] == pid), None) or next(p for p in s["presets"] if p["id"] == s["default"])


def _picture_ok(db: Session, settings: Settings, org_id: int, media_id: int) -> MediaItem:
    from .program import is_image
    m = db.get(MediaItem, media_id)
    if m is None or m.org_id != org_id or m.removed_at is not None or not is_image(m):
        raise Invalid("Choose a picture from the library for the card")
    if getattr(m, "offloaded_at", None) or not media_path(settings.media_dir, m).is_file():
        raise Invalid("That picture isn't on the server")
    return m


def save_settings(db: Session, settings: Settings, org_id: int, presets: list[dict], default: str | None) -> dict:
    if not presets:
        raise Invalid("Keep at least one preset")
    if len(presets) > MAX_PRESETS:
        raise Invalid(f"Up to {MAX_PRESETS} presets")
    out, names = [], set()
    for raw in presets:
        name = str(raw.get("name") or "").strip()
        if not name:
            raise Invalid("Every preset needs a name")
        if name.lower() in names:
            raise Invalid(f"Two presets are called “{name}”")
        names.add(name.lower())
        fade = raw.get("fade_s", 0.5)
        if not isinstance(fade, (int, float)) or not 0 <= fade <= MAX_FADE_S:
            raise Invalid(f"A fade lasts from 0 to {MAX_FADE_S:g} seconds")
        look = raw.get("look") or "black"
        if look not in LOOKS:
            raise Invalid("A blackout shows black or a picture")
        mid = raw.get("media_id")
        if look == "picture":
            if not mid:
                raise Invalid(f"“{name}” shows a picture: choose one")
            mid = _picture_ok(db, settings, org_id, int(mid)).id
        else:
            mid = None
        message = str(raw.get("message") or "").strip()
        if len(message) > MAX_MESSAGE:
            raise Invalid(f"A message is up to {MAX_MESSAGE} characters")
        out.append({"id": str(raw.get("id") or uuid.uuid4().hex[:8])[:40], "name": name[:60], "fade_s": round(float(fade), 2),
                    "look": look, "media_id": mid, "mute": raw.get("mute") is not False, "message": message})
    if len({p["id"] for p in out}) != len(out):
        raise Invalid("Two presets share an id")
    cur = {"presets": out, "default": default if any(p["id"] == default for p in out) else out[0]["id"]}
    row = db.get(ServerState, _key(org_id))
    if row is None:
        db.add(ServerState(key=_key(org_id), value=cur))
    else:
        row.value = json.loads(json.dumps(cur))
    return cur


def uses(db: Session, org_id: int, media_id: int) -> str | None:
    for p in get_settings(db, org_id)["presets"]:
        if p["look"] == "picture" and p["media_id"] == media_id:
            return f"The blackout preset “{p['name']}” uses this picture"
    return None


# ---- One service's blackouts ---------------------------------------------------------------------------------
def items(content: ContentItem | None) -> list[dict]:
    out = []
    for b in (getattr(content, "blackouts", None) or []) if content is not None else []:
        try:
            a, z = float(b["start_s"]), float(b["end_s"])
        except (KeyError, TypeError, ValueError):
            continue
        if z > a >= 0:
            out.append({"id": str(b.get("id") or ""), "start_s": a, "end_s": z, "preset": b.get("preset"), "note": str(b.get("note") or "")[:120]})
    return sorted(out, key=lambda b: b["start_s"])


def save_items(content: ContentItem, rows: list[dict], duration_s: float | None, s: dict) -> list[dict]:
    if len(rows) > MAX_BLACKOUTS:
        raise Invalid(f"Up to {MAX_BLACKOUTS} blackouts on one service")
    out = []
    for r in rows:
        try:
            a, z = float(r["start_s"]), float(r["end_s"])
        except (KeyError, TypeError, ValueError) as e:
            raise Invalid("Every blackout needs a start and an end") from e
        if a < 0 or z <= a:
            raise Invalid("A blackout ends after it starts")
        if z - a < MIN_LENGTH_S:
            raise Invalid("A blackout lasts at least a second")
        if z - a > MAX_LENGTH_S:
            raise Invalid("A blackout lasts up to an hour")
        if duration_s and a >= duration_s:
            raise Invalid(f"{_clock(a)} is past the end of the video ({_clock(duration_s)})")
        if duration_s:
            z = min(z, duration_s)
        pid = r.get("preset")
        if pid is not None and not any(p["id"] == pid for p in s["presets"]):
            raise Invalid("That preset no longer exists")
        out.append({"id": str(r.get("id") or uuid.uuid4().hex[:8])[:40], "start_s": round(a, 2), "end_s": round(z, 2),
                    "preset": pid, "note": str(r.get("note") or "").strip()[:120]})
    out.sort(key=lambda b: b["start_s"])
    for x, y in zip(out, out[1:]):
        if y["start_s"] < x["end_s"]:
            raise Invalid(f"The blackouts at {_clock(x['start_s'])} and {_clock(y['start_s'])} overlap. Make them one")
    content.blackouts = out or None
    return out


def _clock(s: float) -> str:
    s = int(max(0, s))
    return f"{s // 3600}:{s % 3600 // 60:02d}:{s % 60:02d}" if s >= 3600 else f"{s // 60}:{s % 60:02d}"


# ---- Where the pieces go -----------------------------------------------------------------------------------------
def keyframes(settings: Settings, path: Path, a: float, z: float) -> list[float]:
    """Keyframe times between a and z (seconds)."""
    ffprobe = find_tool("ffprobe", settings.ffprobe)
    if not ffprobe or z <= a:
        return []
    try:
        r = subprocess.run([ffprobe, "-v", "error", "-select_streams", "v:0", "-skip_frame", "nokey",
                            "-read_intervals", f"{max(0.0, a):.3f}%{z:.3f}", "-show_entries", "frame=pts_time,best_effort_timestamp_time",
                            "-of", "csv=p=0", str(path)], capture_output=True, text=True, timeout=60)
    except (subprocess.TimeoutExpired, OSError):
        return []
    out = []
    for line in r.stdout.splitlines():
        for cell in line.split(","):
            try:
                out.append(float(cell))
                break
            except ValueError:
                continue
    return sorted(t for t in out if a - 0.01 <= t <= z + 0.01)


def keyframe_after(settings: Settings, path: Path, at: float, end: float) -> float | None:
    """The first keyframe at or after `at`; `end` (the end of the file) when there is none before it; None when
    none was found in the next minute."""
    for ahead in (15, 60):
        found = [t for t in keyframes(settings, path, at, min(end, at + ahead)) if t >= at - 0.01]
        if found:
            return found[0]
        if at + ahead >= end:
            return end
    return None


def spans(db: Session, settings: Settings, org_id: int, content: ContentItem | None, path: Path, start: float,
          duration: float) -> tuple[list[dict], list[str]]:
    """Each stretch that gets a piece: {k1, k2, windows: [{start_s, end_s, preset}]}, keyframe to keyframe, merged
    where two would touch. Ranges before `start` (cut by the intro choice) are left out."""
    from .program import keyframe_before
    s = get_settings(db, org_id)
    notes: list[str] = []
    out: list[dict] = []
    for b in items(content):
        p = preset(s, b["preset"])
        a, z = max(b["start_s"], start), min(b["end_s"], duration)
        if z <= a:
            continue
        f = p["fade_s"]
        target = a - f - LEAD_S - 0.05
        if target <= start + 0.01:
            k1 = start
        else:
            # The piece starts on a keyframe, so the file before it ends cleanly; it is re-encoded from there anyway.
            k1 = keyframe_before(settings, path, target)
            if k1 is None or k1 < start:
                k1 = start if k1 is not None else target
        k2 = keyframe_after(settings, path, min(duration, z + f + 0.05), duration)
        if k2 is None:
            k2 = min(duration, z + f + 60)
        w = {"start_s": a, "end_s": z, "preset": p, "id": b["id"]}
        if out and k1 <= out[-1]["k2"] + 0.01:
            out[-1]["k2"] = max(out[-1]["k2"], k2)
            out[-1]["windows"].append(w)
        else:
            out.append({"k1": round(k1, 6), "k2": round(k2, 6), "windows": [w]})
    return out, notes


# ---- The piece ---------------------------------------------------------------------------------------------------
def _cache_dir(settings: Settings, org_id: int) -> Path:
    return settings.data_dir / "tmp" / "blackouts" / str(org_id)


def _sig_key(main: MediaItem, span: dict, sig: dict, cards: list[str]) -> str:
    raw = json.dumps({"m": main.id, "sha": main.sha256 or main.size, "k1": span["k1"], "k2": span["k2"],
                      "w": [{"a": w["start_s"], "z": w["end_s"], "p": {k: w["preset"][k] for k in ("fade_s", "look", "media_id", "mute", "message")}}
                            for w in span["windows"]], "sig": sig, "cards": cards, "v": VERSION}, sort_keys=True)
    return hashlib.sha256(raw.encode()).hexdigest()[:24]


def _card(settings: Settings, db: Session, org_id: int, p: dict, w: int, h: int) -> Path | None:
    """The full-frame card for a preset (a PNG), or None for plain black with no message."""
    if p["look"] == "black" and not p["message"]:
        return None
    from PIL import Image, ImageDraw, ImageFont, ImageOps
    pic = None
    if p["look"] == "picture" and p["media_id"]:
        m = db.get(MediaItem, p["media_id"])
        if m is not None and m.org_id == org_id and m.removed_at is None:
            src = media_path(settings.media_dir, m)
            if src.is_file():
                pic = src
    key = hashlib.sha256(json.dumps({"p": {k: p[k] for k in ("look", "media_id", "message")}, "w": w, "h": h,
                                     "pic": pic.stat().st_size if pic else None, "v": VERSION}, sort_keys=True).encode()).hexdigest()[:20]
    out = _cache_dir(settings, org_id) / f"card-{key}.png"
    if out.is_file():
        return out
    out.parent.mkdir(parents=True, exist_ok=True)
    img = Image.new("RGB", (w, h), (0, 0, 0))
    if pic is not None:
        try:
            with Image.open(pic) as im:
                im = ImageOps.exif_transpose(im).convert("RGB")
                im.thumbnail((w, h))
                img.paste(im, ((w - im.width) // 2, (h - im.height) // 2))
        except OSError:
            log.warning("blackout card picture %s couldn't be read; using black", p["media_id"])
    if p["message"]:
        draw = ImageDraw.Draw(img, "RGBA")
        size = max(18, h // 16)
        font = ImageFont.load_default(size=size)
        words, lines, cur = p["message"].split(), [], ""
        for word in words:
            t = f"{cur} {word}".strip()
            if cur and draw.textlength(t, font=font) > w * 0.8:
                lines.append(cur)
                cur = word
            else:
                cur = t
        if cur:
            lines.append(cur)
        lh = int(size * 1.3)
        block = lh * len(lines)
        y0 = (h - block) // 2 if pic is None else h - block - h // 10
        if pic is not None:
            draw.rectangle([0, y0 - lh // 2, w, y0 + block + lh // 2], fill=(0, 0, 0, 170))
        for i, line in enumerate(lines):
            tw = draw.textlength(line, font=font)
            draw.text(((w - tw) / 2, y0 + i * lh), line, font=font, fill=(255, 255, 255))
    part = out.with_name(f"{out.stem}.part-{uuid.uuid4().hex[:8]}.png")
    img.save(part)
    part.replace(out)
    return out


def encode_cmd(ffmpeg: str, src: Path, span: dict, sig: dict, cards: list[Path | None], out: Path) -> list[str]:
    """ffmpeg command for one piece: the recording from k1 to k2 with each window's card faded over it and the sound
    muted where the preset says. Times inside the piece start at 0 (setpts), so the fades are placed exactly."""
    v, a = sig["video"], sig.get("audio")
    W, H, fps = v["width"], v["height"], v["fps"]
    k1, k2 = span["k1"], span["k2"]
    length = k2 - k1
    gop = max(1, round(float(Fraction(fps))))
    cmd = [ffmpeg, "-hide_banner", "-nostdin", "-loglevel", "error", "-y", "-ss", f"{k1:.6f}", "-i", str(src), "-t", f"{length:.6f}"]
    graph = ["[0:v]setpts=PTS-STARTPTS[v0]"]
    last = "v0"
    for i, (w, card) in enumerate(zip(span["windows"], cards), start=1):
        f = max(float(w["preset"]["fade_s"]), 0.04)
        sa, sz = w["start_s"] - k1, w["end_s"] - k1
        if card is None:
            cmd += ["-f", "lavfi", "-i", f"color=c=black:s={W}x{H}:r={fps}:d={length:.6f}"]
        else:
            cmd += ["-loop", "1", "-framerate", fps, "-t", f"{length:.6f}", "-i", str(card)]
        # alpha fades: transparent before (sa - f), fully up a frame or two before sa until sz, transparent again after sz + f
        graph.append(f"[{i}:v]scale={W}:{H},setsar=1,format=yuva420p,setpts=PTS-STARTPTS,"
                     f"fade=t=in:st={max(0.0, sa - f - LEAD_S):.3f}:d={f:.3f}:alpha=1,fade=t=out:st={sz:.3f}:d={f:.3f}:alpha=1[c{i}]")
        graph.append(f"[{last}][c{i}]overlay=eof_action=pass:format=auto[v{i}]")
        last = f"v{i}"
    graph.append(f"[{last}]fps={fps},format=yuv420p[vout]")
    if a is not None:
        mutes = []
        for w in span["windows"]:
            if w["preset"]["mute"]:
                r = max(float(w["preset"]["fade_s"]), 0.05)
                sa, sz = w["start_s"] - k1, w["end_s"] - k1
                # silent from a little before the range to a little after it (AAC smears a few ms across a change)
                mutes.append(f"clip(max(({sa - LEAD_S:.3f}-t)/{r:.3f},(t-{sz + LEAD_S:.3f})/{r:.3f}),0,1)")
        vol = "*".join(mutes) if mutes else "1"
        graph.append(f"[0:a]asetpts=PTS-STARTPTS,volume=eval=frame:volume='{vol}'[aout]")
    cmd += ["-filter_complex", ";".join(graph), "-map", "[vout]"]
    if a is not None:
        cmd += ["-map", "[aout]"]
    cmd += ["-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-maxrate", "10M", "-bufsize", "20M",
            "-profile:v", "high", "-pix_fmt", "yuv420p", "-g", str(gop), "-keyint_min", str(gop), "-bf", "0",
            "-x264-params", "repeat-headers=1", "-t", f"{length:.6f}"]
    if sig.get("timescale"):
        cmd += ["-video_track_timescale", str(sig["timescale"])]
    if a is not None:
        cmd += ["-c:a", "aac", "-b:a", "160k", "-ar", str(a["rate"]), "-ac", str(a["channels"])]
    else:
        cmd += ["-an"]
    return cmd + ["-movflags", "+faststart", "-f", "mp4", str(out)]


def _timescale(settings: Settings, path: Path) -> int | None:
    ffprobe = find_tool("ffprobe", settings.ffprobe)
    if not ffprobe:
        return None
    try:
        r = subprocess.run([ffprobe, "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=time_base", "-of", "csv=p=0", str(path)],
                           capture_output=True, text=True, timeout=30)
        num, _, den = r.stdout.strip().partition("/")
        return int(den) if num.strip() == "1" and den.strip().isdigit() and 1000 <= int(den) <= 10_000_000 else None
    except (subprocess.TimeoutExpired, OSError, ValueError):
        return None


def piece(db: Session, settings: Settings, org_id: int, main: MediaItem, src: Path, span: dict, sig: dict, build: bool) -> Path | None:
    """The piece for one span, from the cache, or made now when `build`. None when it isn't ready."""
    if not sig.get("video"):
        return None
    v = sig["video"]
    sig = {**sig, "timescale": _timescale(settings, src)}
    try:
        cards = [_card(settings, db, org_id, w["preset"], v["width"], v["height"]) for w in span["windows"]]
    except Exception:  # noqa: BLE001 - a card that can't be drawn falls back to black, never to the picture underneath
        log.exception("blackout card couldn't be drawn; using black")
        cards = [None] * len(span["windows"])
    folder = _cache_dir(settings, org_id)
    out = folder / f"{_sig_key(main, span, sig, [str(c.name) if c else '' for c in cards])}.mp4"
    if out.is_file() and out.stat().st_size > 0:
        try:
            os.utime(out)
        except OSError:
            pass
        return out
    if not build:
        return None
    ffmpeg = find_tool("ffmpeg", settings.ffmpeg)
    if not ffmpeg or not src.is_file():
        return None
    folder.mkdir(parents=True, exist_ok=True)
    part = out.with_name(f"{out.stem}.part-{os.getpid()}-{uuid.uuid4().hex[:8]}.mp4")
    from .program import _nice
    length = span["k2"] - span["k1"]
    try:
        r = subprocess.run(encode_cmd(ffmpeg, src, span, sig, cards, part), capture_output=True, timeout=int(length * 20 + 180),
                           preexec_fn=_nice if os.name == "posix" else None)
    except (subprocess.TimeoutExpired, OSError) as e:
        log.warning("blackout piece couldn't be made: %s", e)
        part.unlink(missing_ok=True)
        return None
    if r.returncode != 0 or not part.is_file():
        log.warning("blackout piece couldn't be made: %s", (r.stderr or b"").decode(errors="replace")[-400:])
        part.unlink(missing_ok=True)
        return None
    part.replace(out)
    from .program import _sweep
    _sweep(folder)
    return out


def split(db: Session, settings: Settings, org_id: int, content: ContentItem | None, main: MediaItem, main_part: dict,
          main_s: float, sig: dict, build: bool, air: bool, notes: list[str]) -> list[dict]:
    """The service part split around its blackouts: [main, blackout, main, …]. Each main piece carries an inpoint and
    an outpoint; a blackout piece not ready when it airs is left out, so that stretch is cut, never shown."""
    if not items(content):
        return [main_part]
    src = Path(main_part["file"])
    start = float(main_part["inpoint"] or 0.0)
    sp, more = spans(db, settings, org_id, content, src, start, main_s)
    notes.extend(more)
    if not sp:
        return [main_part]
    parts: list[dict] = []
    pos = start
    for s in sp:
        if s["k1"] > pos + 0.01:
            parts.append({**main_part, "inpoint": round(pos, 6), "outpoint": round(s["k1"], 6), "seconds": round(s["k1"] - pos, 3)})
        f = piece(db, settings, org_id, main, src, s, sig, build)
        label = ", ".join(f"{_clock(w['start_s'])}–{_clock(w['end_s'])}" for w in s["windows"])
        p = {"role": "blackout", "media_id": main.id, "title": f"Blackout {label}", "image": False, "file": str(f) if f else None,
             "inpoint": 0.0, "seconds": round(s["k2"] - s["k1"], 3), "ready": f is not None, "at": round(s["k1"], 3),
             "windows": [{"id": w["id"], "start_s": w["start_s"], "end_s": w["end_s"], "preset": w["preset"]["name"]} for w in s["windows"]]}
        if f is None and air:
            notes.append(f"The blackout at {label} wasn't ready in time, so {_clock(s['k1'])}–{_clock(s['k2'])} was cut out instead of shown.")
        else:
            parts.append(p)
        pos = s["k2"]
    if pos < main_s - 0.05:
        parts.append({**main_part, "inpoint": round(pos, 6), "seconds": round(main_s - pos, 3)})
    return parts


def cut_only(content: ContentItem | None, path: Path, duration: float | None) -> dict | None:
    """The last resort when the running order can't be worked out: the recording with every blacked-out stretch
    (and its fades) cut out, no keyframe lookups and nothing encoded. None when there is nothing to hide."""
    bs = items(content)
    if not bs or not duration:
        return None
    parts: list[dict] = []
    pos, cut = 0.0, []
    for b in bs:
        a, z = max(0.0, b["start_s"] - 1.0), min(duration, b["end_s"] + 1.0)
        if cut and a <= cut[-1][1]:
            cut[-1] = (cut[-1][0], max(cut[-1][1], z))
        else:
            cut.append((a, z))
    base = {"role": "main", "media_id": content.media_id, "title": content.title, "image": False, "file": str(path)}
    for a, z in cut:
        if a > pos + 0.01:
            parts.append({**base, "inpoint": round(pos, 6), "outpoint": round(a, 6), "seconds": round(a - pos, 3)})
        pos = z
    if pos < duration - 0.05:
        parts.append({**base, "inpoint": round(pos, 6), "seconds": round(duration - pos, 3)})
    return {"parts": parts, "total": round(sum(p["seconds"] for p in parts), 3), "start": 0.0, "intro": "own",
            "notes": ["The running order couldn't be worked out, so the blacked-out parts were cut out instead."]}
