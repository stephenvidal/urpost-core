"""Find spoken Bible references in a timed transcript and turn them into on-screen scripture moments.

Input: the transcript.json that the transcripts add-on already writes ({"segments": [{start, end, text}]}).
Word timings are optional ("words": [{w, start, end}] per segment); without them each word's time is spread across its
segment by letters, which is good to about a second. Output: moments {ref, book, chapter, v1, v2, t, hold}.
"""
from __future__ import annotations
import json, re
from dataclasses import dataclass
from pathlib import Path

BOOKS = ["Genesis","Exodus","Leviticus","Numbers","Deuteronomy","Joshua","Judges","Ruth","1 Samuel","2 Samuel","1 Kings","2 Kings",
 "1 Chronicles","2 Chronicles","Ezra","Nehemiah","Esther","Job","Psalms","Proverbs","Ecclesiastes","Song of Solomon","Isaiah","Jeremiah",
 "Lamentations","Ezekiel","Daniel","Hosea","Joel","Amos","Obadiah","Jonah","Micah","Nahum","Habakkuk","Zephaniah","Haggai","Zechariah",
 "Malachi","Matthew","Mark","Luke","John","Acts","Romans","1 Corinthians","2 Corinthians","Galatians","Ephesians","Philippians",
 "Colossians","1 Thessalonians","2 Thessalonians","1 Timothy","2 Timothy","Titus","Philemon","Hebrews","James","1 Peter","2 Peter",
 "1 John","2 John","3 John","Jude","Revelation"]
ALIASES = {"psalm": "Psalms", "songs of solomon": "Song of Solomon", "song of songs": "Song of Solomon", "revelations": "Revelation"}
ORD = {"1": "1", "first": "1", "1st": "1", "one": "1", "2": "2", "second": "2", "2nd": "2", "two": "2", "3": "3", "third": "3", "3rd": "3", "three": "3"}
ONES = {w: i for i, w in enumerate("zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen".split())}
TENS = {w: 10 * i for i, w in enumerate("_ _ twenty thirty forty fifty sixty seventy eighty ninety".split()) if w != "_"}
NUMBERED = {b.split(" ", 1)[1].lower(): b for b in BOOKS if b[0].isdigit()}  # "samuel" -> "1 Samuel" (by prefix)


def _num(tokens: list[str], i: int):
    """Read a number at tokens[i]: '16', 'sixteen', 'one hundred nineteen', 'twenty three'. Returns (value, next index) or None."""
    t = tokens[i] if i < len(tokens) else ""
    if t.isdigit():
        return int(t), i + 1
    val, j, seen = 0, i, False
    while j < len(tokens):
        w = tokens[j]
        if w == "hundred" and seen:
            val *= 100; j += 1; continue
        if w == "and" and seen and j + 1 < len(tokens) and (tokens[j + 1] in ONES or tokens[j + 1] in TENS):
            j += 1; continue
        if w in TENS and (not seen or val % 100 == 0 or val >= 100) and val % 100 < 10 or w in TENS and not seen:
            val += TENS[w]; seen = True; j += 1; continue
        if w in ONES and ONES[w] > 0 and (not seen or val % 10 == 0 and val % 100 != 0 or val % 100 == 0):
            val += ONES[w]; seen = True; j += 1; continue
        break
    return (val, j) if seen else None


def _book_at(tokens: list[str], i: int):
    """A book name starting at tokens[i]: returns (book, next index) or None."""
    t = tokens[i]
    num = None
    j = i
    if t in ORD and i + 1 < len(tokens):
        num, j = ORD[t], i + 1
        t = tokens[j]
    if num:
        for b in BOOKS:
            if b.startswith(num + " ") and b[2:].lower() == t:
                return b, j + 1
        return None
    if t in ALIASES:
        return ALIASES[t], j + 1
    if t == "song" and tokens[j + 1:j + 3] in (["of", "solomon"], ["of", "songs"]):
        return "Song of Solomon", j + 3
    for b in BOOKS:
        if not b[0].isdigit() and b.lower() == t:
            return b, j + 1
    return None


@dataclass
class Moment:
    ref: str; book: str; chapter: int; v1: int; v2: int; t: float; hold: float; spoken: str


def word_text(w: dict) -> str:
    """A word's text: the transcripts add-on calls it "word"; the first proof of concept called it "w"."""
    return str(w.get("word", w.get("w", "")))


def words_of(doc: dict) -> list[tuple[str, float, float]]:
    out = []
    for seg in doc["segments"]:
        ws = seg.get("words")
        if ws:
            out += [(re.sub(r"[^\w':]", "", word_text(w).lower()).strip(":"), w["start"], w["end"]) for w in ws]
            continue
        toks = re.findall(r"[\w']+(?::\d+)?", seg["text"].lower().replace("-", " "))
        total = sum(len(t) + 1 for t in toks) or 1
        t0, dur, acc = seg["start"], seg["end"] - seg["start"], 0
        for t in toks:
            out.append((t, t0 + dur * acc / total, t0 + dur * (acc + len(t) + 1) / total)); acc += len(t) + 1
    return out


def find(doc: dict, bible, wps: float = 2.6, min_hold: float = 7.0, max_hold: float = 24.0) -> list[Moment]:
    """Detect references. `bible` supplies verse counts so a spoken '3:16' is checked against a real verse."""
    ws = words_of(doc)
    toks = [w[0] for w in ws]
    found: list[Moment] = []
    i = 0
    while i < len(toks):
        # tokens like "3:16" are split by words_of only when spoken digits; handle "john 3:16" as one token "3:16"
        b = _book_at(toks, i)
        if not b:
            i += 1; continue
        book, j = b
        while j < len(toks) and toks[j] in ("chapter", "chapters"):
            j += 1
        ch = v1 = v2 = None
        if j < len(toks) and re.fullmatch(r"\d+:\d+", toks[j]):
            ch, v1 = map(int, toks[j].split(":")); v2 = v1; j += 1
        else:
            n = _num(toks, j)
            if not n:
                i += 1; continue
            ch, j = n
            if j < len(toks) and toks[j] in ("verse", "verses", "versus"):
                m = _num(toks, j + 1)
                if m:
                    v1, j = m; v2 = v1
                    if j < len(toks) and toks[j] in ("through", "to", "thru", "until", "and") and (m2 := _num(toks, j + 1)):
                        if m2[0] > v1: v2, j = m2
        if not bible.has(book, ch):
            i += 1; continue
        if v1 is None:  # a bare chapter: show its first verses only if the speaker said nothing more; skip, too vague
            i = j; continue
        v2 = min(v2, bible.verse_count(book, ch))
        text = " ".join(bible.verse(book, ch, v) for v in range(v1, v2 + 1) if bible.verse(book, ch, v))
        if not text:
            i = j; continue
        hold = max(min_hold, min(max_hold, len(text.split()) / wps + 3.0))
        ref = f"{book} {ch}:{v1}" + (f"–{v2}" if v2 != v1 else "")
        found.append(Moment(ref, book, ch, v1, v2, ws[j - 1][2], hold, " ".join(toks[i:j])))
        i = j
    # a moment ends when the next one starts
    for a, b2 in zip(found, found[1:]):
        a.hold = max(3.0, min(a.hold, b2.t - a.t - 0.8))
    return found
