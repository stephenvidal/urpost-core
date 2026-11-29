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
import build_plan, render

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
    for kind, items in (("caption", plan.get("captions", [])), ("card", plan.get("scriptures", [])), ("note", [dict(n, end=1e9) for n in plan.get("notes", [])])):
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
    if theme: plan["theme"] = json.loads(Path(theme).read_text())
    plan["version"] = VERSION
    plan["sync"] = sync_check(plan)
    if require_words and not plan["sync"]["ok"]:
        raise SyncError(plan["sync"])
    pj = json.dumps(plan, sort_keys=True, ensure_ascii=False, indent=1)
    (work / "plan.json").write_text(pj)
    stats = render.render(json.loads(pj), audio, work / "cinematic.mp4", workers, limit, on_progress)
    man = dict(version=VERSION, recording_sha256=sha_file(recording), transcript_sha256=sha_file(tr), bible_sha256=sha_file(Path(bible)),
               plan_sha256=sha(pj.encode()), sync=plan["sync"], scriptures=[(s["ref"], s["t"]) for s in plan["scriptures"]], topics=plan["topics"], render=stats,
               shown={"centre": len(plan["scriptures"]), "notes": len(plan.get("notes", [])), "parts": len(plan["topics"])},
               dropped=(plan.get("editorial") or {}).get("dropped", []), model=(plan.get("editorial") or {}).get("model", ""))
    (work / "manifest.json").write_text(json.dumps(man, indent=1)); return man


class SyncError(Exception):
    """Something would show before it is said or leave before it is finished: nothing is rendered."""


if __name__ == "__main__":
    ap = argparse.ArgumentParser(); ap.add_argument("recording"); ap.add_argument("work"); ap.add_argument("--meta", required=True)
    ap.add_argument("--transcript"); ap.add_argument("--theme"); ap.add_argument("--workers", type=int, default=4); ap.add_argument("--limit", type=float); ap.add_argument("--require-words", action="store_true")
    a = ap.parse_args()
    print(json.dumps(run(Path(a.recording), Path(a.work), json.loads(a.meta), a.transcript and Path(a.transcript), theme=a.theme and Path(a.theme), workers=a.workers, limit=a.limit, require_words=a.require_words), indent=1))
