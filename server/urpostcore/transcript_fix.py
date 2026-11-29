"""Changing words in a timed transcript without losing its timing.

A transcript (transcript.json) is {language, segments: [{start, end, text, words?: [{start, end, word, p?}]}]}. A fix
replaces the words a person (or the church's dictionary) says were misheard with what was really said. The new words take
the time the old ones had, shared out by length, so the cinematic video still shows a verse the moment it is said and
captions still line up. Punctuation around the old words is kept ("Trabaphire," becomes "Tribe of Fire,").

The transcripts add-on carries a copy of `apply` (it ships as one file); tests/test_proofread.py checks both agree."""

from __future__ import annotations

import re

_EDGE = re.compile(r"^(\W*)(.*?)(\W*)$", re.S)


def norm(w: str) -> str:
    return re.sub(r"[^\w']+", "", w.lower()).strip("'")


def tokens(text: str) -> list[str]:
    return [t for t in (norm(x) for x in text.split()) if t]


def _pattern(heard: list[str]) -> re.Pattern:
    gap = r"[^\w']+"
    return re.compile(r"(?<![\w'])" + gap.join(re.escape(t) for t in heard) + r"(?![\w'])", re.I)


def _find(words: list[dict], heard: list[str], start: int = 0) -> int:
    keys = [norm(w.get("word", "")) for w in words]
    n = len(heard)
    for i in range(start, len(keys) - n + 1):
        if keys[i:i + n] == heard:
            return i
    return -1


def _swap_words(words: list[dict], i: int, n: int, correct: str) -> list[dict]:
    """Words i..i+n replaced by `correct`'s words, sharing out the old words' time by length."""
    old = words[i:i + n]
    lead = _EDGE.match(old[0].get("word", "")).group(1)
    tail = _EDGE.match(old[-1].get("word", "")).group(3)
    new = correct.split()
    if not new:
        return words[:i] + words[i + n:]
    t0, t1 = float(old[0]["start"]), float(old[-1]["end"])
    weights = [max(1, len(w)) for w in new]
    total, at, out = sum(weights), t0, []
    for k, (w, wt) in enumerate(zip(new, weights)):
        end = t1 if k == len(new) - 1 else round(at + (t1 - t0) * wt / total, 2)
        text = (lead if k == 0 else "") + w + (tail if k == len(new) - 1 else "")
        out.append({"start": round(at, 2), "end": round(end, 2), "word": text, "p": 1.0, "fixed": True})
        at = end
    return words[:i] + out + words[i + n:]


def apply(seg: dict, heard: str, correct: str, every: bool = False) -> int:
    """Replaces `heard` with `correct` in one segment (its text and, when it has them, its timed words), in place.
    Matching ignores case and punctuation. Returns how many places changed (at most one unless `every`)."""
    want = tokens(heard)
    correct = " ".join(correct.split())
    if not want or not correct or tokens(correct) == want and correct == heard:
        return 0
    n = 0
    words = seg.get("words")
    if words:
        i = 0
        while True:
            i = _find(words, want, i)
            if i < 0:
                break
            words = _swap_words(words, i, len(want), correct)
            i += len(correct.split())
            n += 1
            if not every:
                break
        if n:
            seg["words"] = words
    pat = _pattern(want)
    text = seg.get("text") or ""
    new_text, m = pat.subn(correct, text, count=0 if every else 1)
    if m:
        seg["text"] = new_text
    elif n:  # the words matched but the text was worded differently: rebuild it from the words
        seg["text"] = " ".join(w["word"] for w in seg["words"]).strip()
    return max(n, m)


def apply_dictionary(doc: dict, fixes: dict[str, str]) -> list[dict]:
    """Every fix in the church's dictionary, everywhere in the transcript. Longest heard phrase first, so "Trabaphire
    Ministries" is fixed before "Trabaphire". Returns [{heard, correct, count}] for what changed."""
    done = []
    for heard, correct in sorted(fixes.items(), key=lambda kv: -len(tokens(kv[0]))):
        count = sum(apply(s, heard, correct, every=True) for s in doc.get("segments") or [])
        if count:
            done.append({"heard": heard, "correct": correct, "count": count})
    return done


def _stamp(t: float, sep: str) -> str:
    ms = int(round(t * 1000))
    return f"{ms // 3_600_000:02d}:{ms % 3_600_000 // 60_000:02d}:{ms % 60_000 // 1000:02d}{sep}{ms % 1000:03d}"


def to_vtt(segments: list[dict]) -> str:  # the same as the transcripts add-on writes
    return "WEBVTT\n\n" + "\n".join(f"{_stamp(s['start'], '.')} --> {_stamp(s['end'], '.')}\n{s['text']}\n" for s in segments)


def to_srt(segments: list[dict]) -> str:
    return "\n".join(f"{i}\n{_stamp(s['start'], ',')} --> {_stamp(s['end'], ',')}\n{s['text']}\n" for i, s in enumerate(segments, 1))
