"""One deterministic path from a recording to the cinematic video, with no hand editing:

  recording (uploaded file, or the MPEG-TS the streambox ingest already filed as a library recording)
    -> audio.wav          (ffmpeg, fixed 44.1 kHz stereo)
    -> transcript.json    (the transcripts add-on's file; or faster-whisper here when none is given)
    -> plan.json          (scripture moments + auto chapter tags + title/speaker from the schedule + theme; pure function)
    -> cinematic.mp4      (frames are a pure function of time and plan; H.264/AAC)
  and manifest.json: sha256 of every input, the plan hash and the code version, so a run can be proven repeatable.

Same recording + same transcript + same settings = same plan hash and the same frames."""
from __future__ import annotations
import argparse, hashlib, json, subprocess, sys
from pathlib import Path
HERE = Path(__file__).parent; sys.path.insert(0, str(HERE))
import build_plan, editorial, intro, render

VERSION = "1"
sha = lambda b: hashlib.sha256(b).hexdigest()
def sha_file(p: Path): 
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for c in iter(lambda: f.read(1 << 20), b""): h.update(c)
    return h.hexdigest()


def auto_topics(scs, min_gap=90.0):
    """Chapter tags with nobody choosing them: each scripture that opens a new book or chapter, at least `min_gap` s apart."""
    out, last, seen = [], -1e9, set()
    for s in scs:
        if not s["ref"]: continue
        key = s["ref"].rsplit(":", 1)[0]
        if key in seen or s["t"] - last < min_gap and out: continue
        seen.add(key); last = s["t"]; out.append({"t": round(max(0, s["t"] - 1.5), 2), "title": key})
    return out


def sync_check(plan, tol=0.35):
    """Every caption and card that shows spoken words must appear no earlier than `tol` s before the first word and stay
    until the last word has been said. Items without word timings can't be checked and are listed as such."""
    bad, unchecked = [], 0
    title = [dict(plan["title_card"], text=plan.get("emblem") or plan["title"])] if plan.get("title_card") else []
    for kind, items in (("caption", plan.get("captions", [])), ("card", plan.get("scriptures", [])), ("note", [dict(n, end=1e9) for n in plan.get("notes", [])]),
                        ("title", title)):
        for it in items:
            w = it.get("words")
            if not w:
                unchecked += 1; continue
            shown_from, shown_to = it["t"], it.get("end", it["t"] + it.get("hold", 0))
            if shown_from < w[0] - tol: bad.append(f"{kind} '{it['text'][:40]}' shows {w[0] - shown_from:.2f} s early")
            if shown_to < w[1]: bad.append(f"{kind} '{it['text'][:40]}' leaves {w[1] - shown_to:.2f} s before it is said")
    # Items without word times (a reference card, shown just after "John 3:16" is said) can't drift from words they
    # don't show; they are counted, and only real drift fails the check.
    return {"ok": not bad, "problems": bad, "unchecked": unchecked}


def keep_intro(plan, start):
    """Nothing is drawn over the recording's own intro: anything placed inside it is left out and listed."""
    if start <= 0:
        return []
    out = []
    for key, label in (("scriptures", "centre"), ("notes", "note"), ("topics", "part"), ("captions", "caption")):
        kept = []
        for it in plan.get(key, []):
            if it["t"] < start + 0.5:
                out.append((label, it.get("ref") or it.get("text") or it.get("title", ""), "said during the recording's intro"))
            else:
                kept.append(it)
        plan[key] = kept
    return out


def place_title(plan, doc, meta, start):
    """The lesson's title: shown when the teacher says it (the opening screen, timed to his words), optionally also
    right after the intro, and in quiet stretches when the settings ask for it. Returns what the report says."""
    shown = (plan["title"] + " " + plan.get("title_accent", "")).strip()
    picks = (plan.get("editorial") or {}).get("picks") or meta.get("editorial") or {}
    found = editorial.lesson(doc, picks, shown, after=start, misheard=meta.get("misheard"))
    title = found["title"] or shown
    words = title.split()
    if title != shown:
        plan["title"], plan["title_accent"] = (" ".join(words[:-1]), words[-1]) if len(words) > 1 else (title, "")
    if found["subtitle"]:
        plan["subtitle"] = found["subtitle"]
    plan["emblem"] = title if plan.get("centre_label") == "title" else plan.get("emblem")
    dropped, at = [], found["at"]
    if at:
        t = round(at[0] - 0.12, 2)
        hold = round(min(14.0, max(6.0, at[1] - t + 3.5)), 2)
        plan["title_card"] = {"t": t, "hold": hold, "words": [round(at[0], 2), round(at[1], 2)], "word_t": [round(x - t, 2) for x in at[2]]}
        lo, hi = t - 0.5, t + hold + 1.0
        for key in ("scriptures", "captions"):
            kept = []
            for it in plan.get(key, []):
                end = it.get("end", it["t"] + it.get("hold", 0))
                if it["t"] < hi and end > lo:
                    dropped.append(("centre" if key == "scriptures" else "caption", it.get("ref") or it.get("text", ""), "shown while the title is up"))
                else:
                    kept.append(it)
            plan[key] = kept
    plan["opening_title"] = bool(meta.get("title_after_intro")) or not at
    report = {"text": title, "said_at": plan["title_card"]["t"] if at else None, "source": "AI" if found["source"] == "said" and title != shown else found["source"],
              "after_intro": plan["opening_title"]}
    return report, dropped


def transcribe(audio: Path, out: Path):  # for running by hand only; the add-on uses the transcripts add-on's file
    from faster_whisper import WhisperModel   # same engine as the transcripts add-on
    model = WhisperModel("small", compute_type="int8")
    segs, info = model.transcribe(str(audio), vad_filter=True, word_timestamps=True)
    doc = {"language": info.language, "segments": [{"start": round(s.start, 2), "end": round(s.end, 2), "text": s.text.strip(),
           "words": [{"word": w.word.strip(), "start": round(w.start, 2), "end": round(w.end, 2)} for w in s.words]} for s in segs]}
    out.write_text(json.dumps(doc, ensure_ascii=False, indent=1))


def seconds(path: Path) -> float:
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)],
                         capture_output=True, text=True, check=True).stdout.strip()
    return float(out)


def run(recording: Path, work: Path, meta: dict, transcript: Path | None = None, bible: Path = render.ASSETS / "bible/kjv.json",
        theme: Path | None = None, workers: int = 4, limit: float | None = None, require_words: bool = False, on_progress=None) -> dict:
    """The whole path. `meta["editorial"]` (the AI's picks, as a dict) chooses what is shown; without it only the
    scripture the speaker names or quotes is shown, never verbatim captions."""
    work.mkdir(parents=True, exist_ok=True)
    audio = work / "audio.wav"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(recording), "-vn", "-ac", "2", "-ar", "44100", "-c:a", "pcm_s16le", str(audio)], check=True)
    tr = work / "transcript.json"
    if transcript: tr.write_bytes(Path(transcript).read_bytes())
    else: transcribe(audio, tr)
    meta = {**meta, "duration": meta.get("duration") or seconds(audio)}
    if not meta.get("editorial"):
        meta.setdefault("captions", False); meta.setdefault("phrases", False)
    plan = build_plan.build(tr, bible, meta)
    plan["topics"] = plan.get("topics") or meta.get("topics") or auto_topics(plan["scriptures"])
    # the recording's own intro stays as it is (found in each recording, never a saved copy), then the title
    found = meta.get("intro_found") or intro.detect(recording, meta.get("intro_mode") or "auto", meta.get("intro_s"), meta["duration"])
    plan["start"] = found["end"]
    late = keep_intro(plan, found["end"])
    doc = build_plan.clean(json.loads(tr.read_text()), meta.get("misheard"))
    title, clash = place_title(plan, doc, meta, found["end"])
    if plan.get("editorial") is not None:
        plan["editorial"]["dropped"] = list(plan["editorial"].get("dropped", [])) + late + clash
    if theme: plan["theme"] = json.loads(Path(theme).read_text())
    plan["version"] = VERSION
    plan["sync"] = sync_check(plan)
    if require_words and not plan["sync"]["ok"]:
        raise SyncError(plan["sync"])
    pj = json.dumps(plan, sort_keys=True, ensure_ascii=False, indent=1)
    (work / "plan.json").write_text(pj)
    stats = render.render(json.loads(pj), audio, work / "cinematic.mp4", workers, limit, on_progress, source=recording)
    man = dict(version=VERSION, recording_sha256=sha_file(recording), transcript_sha256=sha_file(tr), bible_sha256=sha_file(Path(bible)),
               plan_sha256=sha(pj.encode()), sync=plan["sync"], scriptures=[(s["ref"], s["t"]) for s in plan["scriptures"]], topics=plan["topics"], render=stats,
               shown={"centre": len(plan["scriptures"]), "notes": len(plan.get("notes", [])), "parts": len(plan["topics"])},
               dropped=(plan.get("editorial") or {}).get("dropped", late + clash), model=(plan.get("editorial") or {}).get("model", ""),
               intro=found, title=title)
    (work / "manifest.json").write_text(json.dumps(man, indent=1)); return man


class SyncError(Exception):
    """Something would show before it is said or leave before it is finished: nothing is rendered."""


if __name__ == "__main__":
    ap = argparse.ArgumentParser(); ap.add_argument("recording"); ap.add_argument("work"); ap.add_argument("--meta", required=True)
    ap.add_argument("--transcript"); ap.add_argument("--theme"); ap.add_argument("--workers", type=int, default=4); ap.add_argument("--limit", type=float); ap.add_argument("--require-words", action="store_true")
    a = ap.parse_args()
    print(json.dumps(run(Path(a.recording), Path(a.work), json.loads(a.meta), a.transcript and Path(a.transcript), theme=a.theme and Path(a.theme), workers=a.workers, limit=a.limit, require_words=a.require_words), indent=1))
