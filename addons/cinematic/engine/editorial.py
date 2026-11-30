"""The editorial pass: an AI reads the word-timed transcript and decides WHAT is worth showing; code decides WHEN and WHERE.

The model never writes times or positions. It returns quotes copied from the transcript, and code finds each quote in
the timed words (so its time is exact), checks it, and places it by fixed rules:

  centre stage  one thing at a time: a scripture (named or quoted) beats a key line; the spoken spans of two centre items are
                at least 1 s apart; a key line must be the speaker's own words.
  notes rail    short takeaways in the church's voice (max 8 words), each anchored to the moment it is taught;
                they build up on the right like a study sheet, at most RAIL_MAX visible.
  part titles   lower left, at a quote that opens a new movement of the teaching.

The model's answer is stored in the plan with its model name, so a re-render reuses it and stays repeatable; asking
again is a person's choice. Anything that fails a check is dropped and listed, never shown."""
from __future__ import annotations
import json, re
from scripture import word_text

RAIL_MAX, NOTE_WORDS, KEY_WORDS = 4, 8, 14

PROMPT = """You are the editor of a reverent, cinematic re-presentation of a recorded Bible study for {church}.
The viewer hears the teacher; the screen should show only what helps them follow and remember. Do not caption everything.
From the transcript below (one numbered line each), return JSON:
{{"parts": [{{"title": "2-5 words", "quote": "exact words from the transcript where this movement starts"}}],
  "key_lines": [{{"quote": "a short, strong sentence copied exactly, max {key} words"}}],
  "notes": [{{"text": "a takeaway in plain words, max {note} words", "quote": "exact words where it is taught"}}],
  "scriptures": [{{"ref": "Book chapter:verse", "quote": "exact words where it is read or quoted"}}],
  "lesson": {{"title": "the lesson's title exactly as the teacher announces it, or empty", "subtitle": "its subtitle if he gives one, else empty",
             "quote": "exact words where he announces the title, or empty"}}}}
Rules: quotes must be copied exactly from the transcript; choose few, strong moments (about one key line per minute,
one note per 1-2 minutes); the lesson title only if the teacher says it (often after the opening scripture); never invent doctrine or put words in the teacher's mouth; key lines are the teacher's own
words; notes may rephrase but must stay faithful; list a scripture only if it is read, quoted or named.
Brand voice: {brand}
Transcript:
{lines}"""


def prompt_for(doc, church, brand=""):
    lines = "\n".join(f"{i + 1}. {s['text']}" for i, s in enumerate(doc["segments"]))
    return PROMPT.format(church=church, brand=brand or "(none)", lines=lines, key=KEY_WORDS, note=NOTE_WORDS)


norm = lambda w: re.sub(r"[^a-z0-9']", "", w.lower())


def find(doc, quote, loose=False):
    """(start, end, word starts) of the quote in the timed words, or None. Exact word match after normalising. With
    `loose` (parts, notes and scripture anchors, whose words are never shown), a quote the model copied a little wrong
    is still placed when its first five words and its last three are there, in that order, within twice its length."""
    ws = [w for s in doc["segments"] for w in s.get("words", [])]
    toks, q = [norm(word_text(w)) for w in ws], [norm(x) for x in quote.split() if norm(x)]
    if not q:
        return None
    for i in range(len(toks) - len(q) + 1):
        if toks[i:i + len(q)] == q:
            return ws[i]["start"], ws[i + len(q) - 1]["end"], [w["start"] for w in ws[i:i + len(q)]]
    if loose and len(q) >= 8:
        head, tail = q[:5], q[-3:]
        for i in range(len(toks) - 4):
            if toks[i:i + 5] == head:
                for j in range(i + 5, min(len(toks) - 2, i + 2 * len(q)) + 1):
                    if toks[j:j + 3] == tail:
                        return ws[i]["start"], ws[j + 2]["end"], [w["start"] for w in ws[i:j + 3]]
    return None


def apply(doc, ed, bible, lead=0.12, misheard=None):
    """Turn the editor's picks into timed plan items. Returns (centre cards, notes, parts, dropped)."""
    dropped, centre, notes, parts = [], [], [], []
    for p in ed.get("parts", []):
        f = find(doc, p["quote"], loose=True)
        if f: parts.append({"t": round(f[0] - lead, 2), "title": p["title"][:40]})
        else: dropped.append(("part", p["title"], "quote not in transcript"))
    for s in ed.get("scriptures", []):
        m = re.match(r"^\s*((?:[123] )?[A-Za-z ]+?)\s+(\d+):(\d+)(?:[-–](\d+))?\s*$", s.get("ref", ""))
        f = find(doc, s["quote"], loose=True)
        if not m or not f: dropped.append(("scripture", s.get("ref"), "bad reference or quote not in transcript")); continue
        book = "Psalms" if m.group(1).strip() == "Psalm" else m.group(1).strip()
        ch, v1 = int(m.group(2)), int(m.group(3)); v2 = int(m.group(4) or v1)
        if not bible.has(book, ch) or not bible.verse(book, ch, v1):
            dropped.append(("scripture", s["ref"], "no such verse")); continue
        text = re.sub(r"[{}¶]", "", " ".join(bible.verse(book, ch, v) for v in range(v1, v2 + 1)))
        hold = max(f[1] - f[0] + 2.0, len(text.split()) / 2.6 + 3.0)
        centre.append(dict(kind="verse", prio=2, ref=f"{book} {ch}:{v1}" + (f"–{v2}" if v2 != v1 else ""), t=round(f[0] - lead, 2),
                           hold=round(hold, 2), text=text, words=[round(f[0], 2), round(f[1], 2)]))
    for k in ed.get("key_lines", []):
        f = find(doc, k["quote"]); n = len(k["quote"].split())
        if not f or n > KEY_WORDS: dropped.append(("key line", k["quote"], "not verbatim or too long")); continue
        t0 = f[0] - lead
        shown = k["quote"].strip()
        for bad, good in (misheard or {}).items(): shown = re.sub(bad, good, shown, flags=re.I)
        centre.append(dict(kind="phrase", prio=1, ref="", t=round(t0, 2), hold=round(max(3.5, f[1] - f[0] + 1.6), 2), text=shown,
                           words=[round(f[0], 2), round(f[1], 2)], word_t=[round(x - t0, 2) for x in f[2]]))
    for n in ed.get("notes", []):
        f = find(doc, n["quote"], loose=True)
        if not f or len(n["text"].split()) > NOTE_WORDS: dropped.append(("note", n["text"], "quote not in transcript or too long")); continue
        notes.append({"t": round(f[0] - lead, 2), "text": n["text"].strip(), "words": [round(f[0], 2), round(f[1], 2)]})
    # centre stage: one at a time, scripture first, spaced out
    centre.sort(key=lambda c: (-c["prio"], c["t"])); kept = []
    for c in centre:
        if all(c["words"][0] >= k["words"][1] + 1.0 or k["words"][0] >= c["words"][1] + 1.0 for k in kept):   # spoken spans never overlap
            kept.append(c)
        else: dropped.append(("centre", c.get("ref") or c["text"], "clashes with a stronger moment"))
    kept.sort(key=lambda c: c["t"])
    for a, b in zip(kept, kept[1:]): a["hold"] = round(max(a["words"][1] - a["t"] + 0.35, min(a["hold"], b["t"] - a["t"] - 0.5)), 2)
    for c in kept: c.pop("prio")
    return kept, sorted(notes, key=lambda n: n["t"]), sorted(parts, key=lambda p: p["t"]), dropped


# ---- The lesson's title, shown when the teacher says it (Nov 30, 2026) ------------------------------------------------
TITLE_MIN_WORDS = 2


def find_title(doc, title, after=0.0, before=None):
    """(start, end, word starts) where the teacher says `title`, first time after `after` s. Word for word after
    normalising; failing that, a stretch of at most len+3 words that holds at least 80% of the title's words in order
    and starts and ends on one of them. A one-word title is never searched for (too easy to hear by chance)."""
    q = [norm(x) for x in title.split() if norm(x)]
    if len(q) < TITLE_MIN_WORDS:
        return None
    ws = [w for s in doc["segments"] for w in s.get("words", []) if w["start"] >= after and (before is None or w["start"] <= before)]
    toks = [norm(word_text(w)) for w in ws]
    for i in range(len(toks) - len(q) + 1):
        if toks[i:i + len(q)] == q:
            return ws[i]["start"], ws[i + len(q) - 1]["end"], [w["start"] for w in ws[i:i + len(q)]]
    need = -(-len(q) * 4 // 5)
    for i, tk in enumerate(toks):
        if tk not in q[:2]:
            continue
        k, hit, last = (0 if tk == q[0] else 1), 0, None
        for j in range(i, min(len(toks), i + len(q) + 3)):
            if k < len(q) and toks[j] == q[k]:
                k += 1
            elif k + 1 < len(q) and toks[j] == q[k + 1]:      # the teacher left out one title word
                k += 2
            else:
                continue
            hit += 1; last = j
            if k >= len(q):
                break
        if hit >= need and last is not None:
            return ws[i]["start"], ws[last]["end"], [w["start"] for w in ws[i:last + 1]]
    return None


def lesson(doc, picks, fallback_title, after=0.0, misheard=None):
    """The title to show and when the teacher says it. The AI's lesson title is used only if its words are really said
    near its quote (so it can't invent one); else the service's own title is looked for in the transcript.
    Returns {'title', 'subtitle', 'source', 'at': (start, end, word starts) or None}."""
    def fix(text):
        for bad, good in (misheard or {}).items(): text = re.sub(bad, good, text, flags=re.I)
        return " ".join(text.split())
    ai = (picks or {}).get("lesson") if isinstance(picks, dict) else None
    if isinstance(ai, dict) and (ai.get("title") or "").strip():
        f = find(doc, ai.get("quote") or "", loose=True) if (ai.get("quote") or "").strip() else None
        near = f[0] - 3.0 if f else after
        if near >= after - 3.0:
            at = find_title(doc, ai["title"], after=max(after, near), before=(f[1] + 20.0) if f else None)
            if at:
                sub = (ai.get("subtitle") or "").strip()
                if sub and not find_title(doc, sub, after=at[0], before=at[1] + 30.0):
                    sub = ""                                        # shown only if he says it too
                return {"title": fix(ai["title"].strip())[:90], "subtitle": fix(sub)[:120], "source": "said", "at": at}
    at = find_title(doc, fallback_title, after=after) if fallback_title else None
    return {"title": fallback_title, "subtitle": "", "source": "said" if at else "service", "at": at}
