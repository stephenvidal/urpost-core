"""Checking a transcript before it is used (Stephen, Nov 29, 2026: "a refinement to the transcript before running the
video recreation ... this also part of the training on the custom dictionary").

The speech tool mishears names ("Trabaphire" for Tribe of Fire), Bible books and church words, and it knows when it is
unsure (each word carries a probability). A `proofread` job (taken by the cinematic add-on, which has the church's AI
key) asks the AI for the places that look misheard; core checks every suggestion against the transcript itself (the
words must really be there), adds the places the speech tool was least sure of, and keeps them as one
`TranscriptReview`. Nothing in the transcript changes until a person decides:

  accept  the suggestion (or their own wording) replaces the heard words, keeping their timing (transcript_fix.apply)
  keep    the words were right as heard
  remember  the fix also goes into the brand voice's transcript fixes ("Heard as" / "Really said"), so drafts read it
          and the next transcripts are corrected by themselves; like every brand voice change it is a draft an Admin
          approves before it is used

Saving rewrites transcript.json and its captions in place (same library items, so whatever points at them keeps
working) and, when a cinematic version was waiting for the check, queues it. A review never approves anything."""

from __future__ import annotations

import hashlib
import json
from typing import Any

from . import addons, brand, transcript_fix, versions
from .config import Settings
from .models import Job, MediaItem, Organization, TranscriptReview, as_utc, now
from .scope import Scope
from .storage import media_path

KIND = "proofread"
KINDS = ("name", "scripture", "word", "unclear")
UNSURE_P = 0.45   # a word the speech tool gave less than this is "not sure"
MAX_UNSURE = 15   # the least sure places only, so a long service isn't a wall of doubts
MAX_ITEMS = 60
MAX_HEARD = 8     # words; a suggestion is about a name or a phrase, never a sentence rewrite
MAX_SUGGEST = 12


# ---- What the church already knows ------------------------------------------------------------------------------
def dictionary(scope: Scope) -> dict:
    """The approved brand voice's transcript fixes and the names the speech tool should expect."""
    found = brand.approved(scope)
    org = scope.db.get(Organization, scope.org_id)
    data = found[1] if found else brand.BrandData()
    names = [*data.names(), *([org.name] if org else [])]
    for sp in data.speakers:
        names += [x for x in (sp.refer_as, " ".join(y for y in (sp.title, sp.name) if y)) if x]
    fixes = {f.heard: f.correct for f in data.misheard if f.heard and f.correct}
    names += list(fixes.values())
    seen, out = set(), []
    for n in names:
        if n and n.lower() not in seen:
            seen.add(n.lower())
            out.append(n)
    return {"fixes": fixes, "names": out[:40], "brand_rev": found[0] if found else None}


def read_doc(settings: Settings, tr: MediaItem) -> dict | None:
    try:
        doc = json.loads(media_path(settings.media_dir, tr).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return doc if isinstance(doc, dict) else None


# ---- Building the list ------------------------------------------------------------------------------------------
def _span(seg: dict, heard: list[str]) -> tuple[float, float, int, int] | None:
    """Where the heard words are in the segment: (start, end, first word, word count), or None if they aren't there."""
    words = seg.get("words") or []
    if words:
        i = transcript_fix._find(words, heard)
        if i < 0:
            return None
        return float(words[i]["start"]), float(words[i + len(heard) - 1]["end"]), i, len(heard)
    if not transcript_fix._pattern(heard).search(seg.get("text") or ""):
        return None
    return float(seg.get("start") or 0), float(seg.get("end") or 0), -1, 0


def check_ai(doc: dict, raw: Any, known: dict) -> list[dict]:
    """The AI's suggestions that hold up: the words are really in that line, short, not already the church's own
    spelling. Anything else is dropped without a word: a suggestion that can't be checked is never shown."""
    segs = doc.get("segments") or []
    right = {c.lower() for c in (known.get("fixes") or {}).values()} | {n.lower() for n in known.get("names") or []}
    out, seen = [], set()
    for x in raw if isinstance(raw, list) else []:
        if not isinstance(x, dict):
            continue
        try:
            n = int(x.get("line"))
        except (TypeError, ValueError):
            continue
        heard_text = " ".join(str(x.get("heard") or "").split())
        heard = transcript_fix.tokens(heard_text)
        if not (0 <= n < len(segs)) or not heard or len(heard) > MAX_HEARD:
            continue
        suggest = " ".join(str(x.get("suggest") or "").split())
        if len(suggest.split()) > MAX_SUGGEST:
            continue
        if suggest == heard_text or heard_text.lower() in right and transcript_fix.tokens(suggest) == heard:
            suggest = ""  # nothing to change: at most a place to listen again
        if heard_text.lower() in right and not suggest:
            continue  # already the church's own spelling
        span = _span(segs[n], heard)
        if span is None or (n, tuple(heard)) in seen:
            continue
        seen.add((n, tuple(heard)))
        kind = x.get("kind") if x.get("kind") in KINDS else "word"
        out.append({"seg": n, "start": span[0], "end": span[1], "w": [span[2], span[3]], "heard": heard_text, "suggest": suggest,
                    "why": " ".join(str(x.get("why") or "").split())[:200], "kind": kind, "source": "ai"})
    return out


def unsure_spots(doc: dict, taken: list[dict]) -> list[dict]:
    """Runs of words the speech tool itself gave a low probability, least sure first, not already in the AI's list."""
    busy = {(t["seg"], k) for t in taken if t["w"][0] >= 0 for k in range(t["w"][0], t["w"][0] + t["w"][1])}
    runs = []
    for n, seg in enumerate(doc.get("segments") or []):
        words = seg.get("words") or []
        i = 0
        while i < len(words):
            p = words[i].get("p")
            if p is None or p >= UNSURE_P or (n, i) in busy:
                i += 1
                continue
            j = i
            while j < len(words) and words[j].get("p") is not None and words[j]["p"] < UNSURE_P and (n, j) not in busy and j - i < MAX_HEARD:
                j += 1
            run = words[i:j]
            if any(len(transcript_fix.norm(w["word"])) >= 4 for w in run):
                heard = " ".join(transcript_fix._EDGE.match(w["word"]).group(2) for w in run)
                runs.append((sum(w["p"] for w in run) / len(run), {
                    "seg": n, "start": float(run[0]["start"]), "end": float(run[-1]["end"]), "w": [i, j - i], "heard": heard, "suggest": "",
                    "why": "The speech tool wasn't sure it heard this", "kind": "unclear", "source": "speech"}))
            i = j
    runs.sort(key=lambda r: r[0])
    return [r[1] for r in runs[:MAX_UNSURE]]


def build_items(doc: dict, raw: Any, known: dict) -> list[dict]:
    ai = check_ai(doc, raw, known)
    items = sorted(ai + unsure_spots(doc, ai), key=lambda x: (x["start"], x["seg"]))[:MAX_ITEMS]
    for k, it in enumerate(items, 1):
        it.update(id=k, decision=None, final=None, remember=it["kind"] == "name" and bool(it["suggest"]))
    return items


# ---- Asking for a check -------------------------------------------------------------------------------------------
def jobs_for(scope: Scope, transcript_id: int) -> list[Job]:
    return [j for j in scope.all(Job, Job.kind == KIND, order_by=Job.id) if (j.subject or {}).get("transcript_id") == transcript_id]


def latest(scope: Scope, tr: MediaItem) -> TranscriptReview | None:
    rows = scope.all(TranscriptReview, TranscriptReview.transcript_id == tr.id, order_by=TranscriptReview.id)
    return rows[-1] if rows else None


def request(scope: Scope, rec: MediaItem, tr: MediaItem, then_content_id: int | None = None, by: str = "person",
            context: dict | None = None) -> Job | None:
    """Queues a check of this transcript (or joins the one already queued). None when no add-on takes `proofread`."""
    if KIND not in addons.registered_kinds(scope):
        return None
    for j in jobs_for(scope, tr.id):
        if j.status in ("queued", "leased"):
            if then_content_id:
                j.payload = {**(j.payload or {}), "then_cinematic": then_content_id, "then_by": by}
            return j
    known = dictionary(scope)
    payload = {"dictionary": known, "context": context or {}, "sha256": tr.sha256}
    if then_content_id:
        payload |= {"then_cinematic": then_content_id, "then_by": by}
    j = addons.enqueue(scope, KIND, {"media_id": rec.id, "transcript_id": tr.id}, payload, max_attempts=2)
    scope.audit("proofread.queued", str(tr.id), job=j.id, by=by)
    return j


def after_job(scope: Scope, settings: Settings, job: Job, result: dict) -> TranscriptReview | None:
    """The add-on answered: keep what holds up as the review. With nothing to check, a waiting cinematic version goes on."""
    tr = scope.get(MediaItem, (job.subject or {}).get("transcript_id") or 0)
    doc = read_doc(settings, tr) if tr else None
    if tr is None or doc is None:
        return None
    p = job.payload or {}
    items = build_items(doc, (result or {}).get("items"), p.get("dictionary") or {})
    for old in scope.all(TranscriptReview, TranscriptReview.transcript_id == tr.id, TranscriptReview.status == "open"):
        old.status = "stale"  # a newer check replaces an unanswered one
    rv = scope.add(TranscriptReview(recording_id=tr.parent_id or 0, transcript_id=tr.id, job_id=job.id, items=items,
                                    status="open" if items else "clean", model=str((result or {}).get("model") or "")[:120],
                                    then_content_id=p.get("then_cinematic"), then_by=p.get("then_by") or "person",
                                    result={"asked": len((result or {}).get("items") or []), "kept_ai": sum(1 for i in items if i["source"] == "ai")}))
    scope.db.flush()
    scope.audit("proofread.ready", str(tr.id), review=rv.id, items=len(items))
    if not items:
        _continue(scope, rv)
    return rv


def _continue(scope: Scope, rv: TranscriptReview) -> None:
    if not rv.then_content_id:
        return
    from . import cinematic

    cinematic.after_review(scope, rv)


# ---- What a person sees ----------------------------------------------------------------------------------------
def view(rv: TranscriptReview | None, doc: dict | None = None) -> dict | None:
    if rv is None:
        return None
    segs = (doc or {}).get("segments") or []
    items = []
    for it in rv.items or []:
        line = segs[it["seg"]]["text"] if doc and 0 <= it["seg"] < len(segs) else ""
        items.append({k: it.get(k) for k in ("id", "seg", "start", "end", "heard", "suggest", "why", "kind", "source", "decision", "final", "remember")}
                     | {"line": line})
    return {"id": rv.id, "status": rv.status, "transcript_id": rv.transcript_id, "recording_id": rv.recording_id, "model": rv.model,
            "items": items, "then_content_id": rv.then_content_id, "result": rv.result or {},
            "created_at": as_utc(rv.created_at).isoformat(), "saved_at": as_utc(rv.saved_at).isoformat() if rv.saved_at else None}


# ---- Saving the decisions ---------------------------------------------------------------------------------------
class ReviewError(Exception):
    def __init__(self, message: str, status: int = 409) -> None:
        super().__init__(message)
        self.status = status


def _rewrite(settings: Settings, m: MediaItem, text: str) -> None:
    data = text.encode("utf-8")
    path = media_path(settings.media_dir, m)
    tmp = path.with_suffix(path.suffix + ".part")
    tmp.write_bytes(data)
    tmp.replace(path)
    m.size, m.sha256 = len(data), hashlib.sha256(data).hexdigest()


def _teach(scope: Scope, user_id: int, fixes: list[tuple[str, str]]) -> dict:
    """Adds fixes to the brand voice's open draft (starting one from the approved version). An Admin approves it."""
    if not fixes:
        return {}
    v = versions.draft(scope, brand.SCOPE)
    if v is None:
        data = None
        if versions.current(scope, brand.SCOPE) is None:
            org = scope.db.get(Organization, scope.org_id)
            data = brand.starter(org.name if org else "").model_dump()
        v = versions.start_draft(scope, brand.SCOPE, user_id, data)
    d = brand.clean(v.data)
    have = {f.heard.lower(): f for f in d.misheard}
    added, changed = [], []
    for heard, correct in fixes:
        cur = have.get(heard.lower())
        if cur is None:
            if len(d.misheard) >= brand.MAX_FIXES:
                break
            f = brand.Fix(heard=heard, correct=correct)
            d.misheard.append(f)
            have[heard.lower()] = f
            added.append(heard)
        elif cur.correct != correct:
            cur.correct = correct
            changed.append(heard)
    if added or changed:
        versions.edit_draft(v, d.model_dump(), None)
    return {"brand_rev": v.rev, "added": added, "changed": changed}


def save(scope: Scope, settings: Settings, rv: TranscriptReview, decisions: list[dict], user_id: int, may_teach: bool) -> dict:
    """Writes the accepted fixes into the transcript and its captions, teaches the remembered ones, and lets a waiting
    cinematic version go on. Undecided places are kept as heard."""
    if rv.status != "open":
        raise ReviewError("This check was already saved" if rv.status == "saved" else "A newer check of this transcript replaced this one")
    tr = scope.get(MediaItem, rv.transcript_id)
    doc = read_doc(settings, tr) if tr and tr.removed_at is None else None
    if doc is None:
        raise ReviewError("The transcript is gone", 404)
    by_id = {d.get("id"): d for d in decisions if isinstance(d, dict)}
    segs = doc.get("segments") or []
    items, applied, missed, teach = [], 0, [], []
    for it in rv.items or []:
        it = dict(it)
        d = by_id.get(it["id"]) or {}
        action = d.get("action") if d.get("action") in ("accept", "keep") else "keep"
        final = " ".join(str(d.get("text") if d.get("text") is not None else it.get("suggest") or "").split())[:200]
        if action == "accept" and final and final != it["heard"]:
            seg = segs[it["seg"]] if 0 <= it["seg"] < len(segs) else None
            if seg is not None and transcript_fix.apply(seg, it["heard"], final):
                applied += 1
                it.update(decision="accept", final=final, remember=bool(d.get("remember")))
                if it["remember"]:
                    teach.append((it["heard"], final))
            else:
                missed.append(it["heard"])
                it.update(decision="keep", final=None, remember=False)
        else:
            it.update(decision="keep", final=None, remember=False)
        items.append(it)
    # a remembered fix is the church's own spelling from now on: put it right everywhere in this transcript too
    also = transcript_fix.apply_dictionary(doc, dict(teach)) if teach else []
    if applied or also:
        doc["reviewed"] = {"review_id": rv.id, "at": now().isoformat()}
        doc.setdefault("fixes", []).extend({"heard": h, "correct": c, "by": "review"} for h, c in teach)
        _rewrite(settings, tr, json.dumps(doc, ensure_ascii=False, indent=1))
        for m in scope.all(MediaItem, MediaItem.parent_id == tr.parent_id, MediaItem.removed_at.is_(None)):
            if m.filename == "captions.vtt":
                _rewrite(settings, m, transcript_fix.to_vtt(segs))
            elif m.filename == "captions.srt":
                _rewrite(settings, m, transcript_fix.to_srt(segs))
    taught = _teach(scope, user_id, teach) if may_teach else {}
    rv.items, rv.status, rv.saved_at, rv.saved_by = items, "saved", now(), user_id
    rv.result = {**(rv.result or {}), "applied": applied, "also": sum(a["count"] for a in also),
                 "missed": missed, "taught": taught, "teach_skipped": len(teach) if teach and not may_teach else 0}
    scope.audit("proofread.saved", str(tr.id), review=rv.id, applied=applied, taught=len(taught.get("added") or []) + len(taught.get("changed") or []))
    _continue(scope, rv)
    return rv.result
