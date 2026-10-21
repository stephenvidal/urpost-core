"""Website articles from a recorded service, to the R.O.R.E. standard in docs/SERMON-ARTICLE-STANDARD.md.

The AI answers in JSON (`SCHEMA`); this code lays out the Markdown, checks what a machine can check (quotes really said,
timestamps inside the recording, Scripture references that exist and were named, sizes), and fills in the 12-point
publication checklist. Anything it cannot verify is left for a person. Nothing here approves or publishes anything.
"""

from __future__ import annotations

import re
from typing import Any

MIN_MESSAGE_WORDS = 1500  # about ten minutes of speech: less than this is held for a person, never padded
BODY_WORDS = (1200, 2000)
EXCERPT_WORDS = (30, 50)
THEMES, HIGHLIGHTS, QUESTIONS, CHAPTERS, QUOTES = (3, 5), (3, 5), (3, 5), (4, 8), 3
SERVICE_TYPES = ["Bible Study", "Praise & Worship", "Special Service"]

_STR_OR_NULL = {"type": ["string", "null"]}
SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "title": {"type": "string"},
        "excerpt": {"type": "string"},
        "service_type": {"type": "string", "enum": SERVICE_TYPES},
        "speaker": _STR_OR_NULL,
        "primary_scripture": _STR_OR_NULL,
        "supporting_scriptures": {"type": "array", "items": {"type": "string"}},
        "topics": {"type": "array", "items": {"type": "string"}},
        "continues": {"type": "boolean"},
        "continuation_note": _STR_OR_NULL,
        "headings": {
            "type": "object",
            "properties": {k: {"type": "string"} for k in ("opening", "glance", "scripture", "highlights", "reflection", "chapters")},
            "required": ["opening", "glance", "scripture", "highlights", "reflection", "chapters"],
            "additionalProperties": False,
        },
        "opening": {"type": "string"},
        "glance": {"type": "string"},
        "central_message": {"type": "string"},
        "scripture_foundation": {"type": "string"},
        "scripture_excerpt": {
            "type": ["object", "null"],
            "properties": {"reference": {"type": "string"}, "text": {"type": "string"}},
            "required": ["reference", "text"],
            "additionalProperties": False,
        },
        "themes": {
            "type": "array",
            "items": {"type": "object", "properties": {"heading": {"type": "string"}, "body": {"type": "string"}},
                      "required": ["heading", "body"], "additionalProperties": False},
        },
        "highlights": {
            "type": "array",
            "items": {"type": "object",
                      "properties": {"takeaway": {"type": "string"}, "explanation": {"type": "string"},
                                     "at": {"type": "number"}, "quote": _STR_OR_NULL},
                      "required": ["takeaway", "explanation", "at", "quote"], "additionalProperties": False},
        },
        "questions": {"type": "array", "items": {"type": "string"}},
        "challenge": {"type": "string"},
        "chapters": {
            "type": "array",
            "items": {"type": "object", "properties": {"at": {"type": "number"}, "title": {"type": "string"}},
                      "required": ["at", "title"], "additionalProperties": False},
        },
        "review_flags": {
            "type": "array",
            "items": {"type": "object", "properties": {"where": {"type": "string"}, "issue": {"type": "string"}},
                      "required": ["where", "issue"], "additionalProperties": False},
        },
    },
    "required": ["title", "excerpt", "service_type", "speaker", "primary_scripture", "supporting_scriptures", "topics", "continues",
                 "continuation_note", "headings", "opening", "glance", "central_message", "scripture_foundation", "scripture_excerpt", "themes",
                 "highlights", "questions", "challenge", "chapters", "review_flags"],
    "additionalProperties": False,
}

SYSTEM = """You turn the transcript of a recorded service of {org} into a website article for its teaching library. A person reviews, edits and approves it before anything is published, so be faithful rather than clever.
The article must teach on its own for a reader who never watches the recording, and still make them want to. It is not a transcript, an academic paper, or a thin devotional. Write in the third person, as an editor faithful to the speaker, at a level any adult reader follows.

Answer with JSON only. What each field is:
- title: the reader-facing teaching title, under 90 characters. excerpt: a 30 to 50 word summary for archive pages.
- service_type: Bible Study, Praise & Worship or Special Service.
- speaker: only if the transcript says who is teaching; otherwise null. Never guess a name.
- primary_scripture / supporting_scriptures: references such as "Colossians 3:1" or "Romans 8:6-8", only passages the speaker actually reads or names.
- topics: 3 to 6 searchable themes. continues: true if the speaker says the teaching carries on in another session; then continuation_note is one sentence for the end of the article saying the study continues (what the speaker says comes next), otherwise null.
- headings: natural headings for this teaching (opening, glance, scripture, highlights, reflection, chapters). Do not reuse generic labels; name the topic.
- opening: 100 to 150 words that begin with the central question, tension or challenge, inviting the reader in without giving every conclusion away.
- glance: 120 to 180 words overview (the primary argument, the central Scripture, the direction), and central_message: one or two sentences.
- scripture_foundation: 150 to 250 words on the primary text and how the speaker uses it, with supporting passages. Make clear which words are Scripture and which are the speaker's interpretation. scripture_excerpt: the primary verse's wording in the King James Version, or null if you are not certain of it word for word.
- themes: three to five meaningful themes, not minute by minute, 500 to 900 words in all. Each has a heading and a body of full paragraphs.
- highlights: three to five substantive insights without repeating the themes. takeaway is one sentence. explanation is two or three sentences. at is the second in the recording where it is said. quote is a sentence copied word for word from the transcript, or null (at most 3 quotes in all, and only ones particularly worth keeping).
- questions: three to five reflection questions that follow from the teaching. challenge: one practical spiritual challenge grounded in the message.
- chapters: 4 to 8 video chapters, each with at (seconds, from the transcript timestamps) and a short title. The first is near the start of the message.
- review_flags: everything a person must check: a name you could not hear clearly, an unclear or incomplete statement, a doubtful transcription, an ambiguous Scripture reference, anything prophetic or doctrinally sensitive. Say where and what. Use [] only if there is truly nothing.

Editorial rules:
1. Preserve doctrinal integrity. Keep the speaker's positions, terms and intended meaning. Never swap in a more conventional interpretation because the teaching is unfamiliar.
2. Quotation marks are only for words the speaker said, copied exactly. Everything else is explanation, never attributed as an exact statement.
3. Never fabricate a Bible reference. Give a reference only if the speaker names or reads that passage. When the speaker paraphrases Scripture, say so; do not present a paraphrase as verbatim Scripture.
4. Edit for readability, not reinterpretation: drop fillers, false starts, redundancies and technical interruptions. Keep repetition that serves the teaching.
5. Keep the speaker's distinctive ministry language (for example spiritual operation, the secret place, the realms of God, the deeper things of God). Clarify through context, not by replacing the terms.
6. Never guess at missing words or silently reconstruct unclear passages: put them in review_flags.
7. If the speaker says the teaching continues, do not write a final conclusion; end by acknowledging that the study goes on.
8. Use only what the transcript says. Do not add stories, names, dates, statistics or claims the speaker did not make.
The transcript came from speech recognition, so fix obvious mishearings in what you write, but never inside a quote."""


# ---- Scripture ------------------------------------------------------------------------------------------
_CHAPTERS = {
    "Genesis": 50, "Exodus": 40, "Leviticus": 27, "Numbers": 36, "Deuteronomy": 34, "Joshua": 24, "Judges": 21, "Ruth": 4,
    "1 Samuel": 31, "2 Samuel": 24, "1 Kings": 22, "2 Kings": 25, "1 Chronicles": 29, "2 Chronicles": 36, "Ezra": 10,
    "Nehemiah": 13, "Esther": 10, "Job": 42, "Psalm": 150, "Proverbs": 31, "Ecclesiastes": 12, "Song of Solomon": 8,
    "Isaiah": 66, "Jeremiah": 52, "Lamentations": 5, "Ezekiel": 48, "Daniel": 12, "Hosea": 14, "Joel": 3, "Amos": 9,
    "Obadiah": 1, "Jonah": 4, "Micah": 7, "Nahum": 3, "Habakkuk": 3, "Zephaniah": 3, "Haggai": 2, "Zechariah": 14,
    "Malachi": 4, "Matthew": 28, "Mark": 16, "Luke": 24, "John": 21, "Acts": 28, "Romans": 16, "1 Corinthians": 16,
    "2 Corinthians": 13, "Galatians": 6, "Ephesians": 6, "Philippians": 4, "Colossians": 4, "1 Thessalonians": 5,
    "2 Thessalonians": 3, "1 Timothy": 6, "2 Timothy": 4, "Titus": 3, "Philemon": 1, "Hebrews": 13, "James": 5,
    "1 Peter": 5, "2 Peter": 3, "1 John": 5, "2 John": 1, "3 John": 1, "Jude": 1, "Revelation": 22,
}
_ALIASES = {"Psalms": "Psalm", "Song of Songs": "Song of Solomon", "Revelations": "Revelation", "Canticles": "Song of Solomon"}
_BARE = {re.sub(r"^[123]\s", "", b) for b in [*_CHAPTERS, *_ALIASES]}
_BOOK_RE = "|".join(sorted((re.escape(b) for b in _BARE), key=len, reverse=True))
REF_RE = re.compile(rf"\b((?:[123]\s)?(?:{_BOOK_RE}))\s+(\d{{1,3}})(?::(\d{{1,3}})(?:\s?[-–—]\s?(\d{{1,3}}))?)?", re.I)
QUOTED_RE = re.compile(r"(?<![\w'’])['‘]([^'’\n]{3,80})['’](?![\w])")
_ORD = {"1": "first", "2": "second", "3": "third"}
_CANON = {b.lower(): b for b in [*_CHAPTERS, *_ALIASES]}


def _chapter(book: str, number: int, has_verse: bool) -> int:
    """'Jude 4' is verse 4: the one-chapter books are cited by verse alone."""
    return 1 if _CHAPTERS[book] == 1 and not has_verse else number


def _no_chapter(book: str, chapter: int) -> str:
    n = _CHAPTERS[book]
    return f"{book} has {n} chapter{'s' if n != 1 else ''}"


def parse_refs(text: str) -> list[tuple[str, int, str]]:
    """(book, chapter, matched text) for each reference-looking phrase. The book is None-safe canonical."""
    found = []
    for m in REF_RE.finditer(text):
        name = re.sub(r"\s+", " ", m.group(1)).lower()
        book = _CANON.get(name)
        if book:
            book = _ALIASES.get(book, book)
            found.append((book, _chapter(book, int(m.group(2)), m.group(3) is not None), m.group(0)))
    return found


def _book_named(book: str, transcript_lc: str) -> bool:
    """Whether the speaker says the book's name (also 'first john' for '1 John', and 'psalms' for 'Psalm')."""
    names = {book.lower()}
    if book == "Psalm":
        names.add("psalms")
    if book[0] in _ORD:
        names |= {f"{_ORD[book[0]]} {book[2:].lower()}", f"{book[0]} {book[2:].lower()}"}
    names |= {f"{n[:-1]}'s" for n in names if n.endswith("s")}  # speech recognition writes "Romans" as "roman's"
    return any(re.search(rf"(?<!\w){re.escape(n)}(?!\w)", transcript_lc) for n in names)


def check_scripture(refs: list[str], text: str, transcript: str) -> tuple[list[str], list[str]]:
    """(references that hold up, problems). A reference holds up if its book and chapter exist and the speaker names the book."""
    lc, good, problems = transcript.lower(), [], []
    for ref in refs:
        parsed = parse_refs(ref)
        if not parsed:
            problems.append(f"\"{ref}\" isn't a reference I can check; confirm book, chapter and verse")
            continue
        book, chapter, _ = parsed[0]
        if chapter > _CHAPTERS[book]:
            problems.append(f"{ref} doesn't exist: {_no_chapter(book, chapter)}")
        elif not _book_named(book, lc):
            problems.append(f"{ref} isn't named in the recording; confirm the speaker used it")
        else:
            good.append(ref)
    seen = {r.lower() for r in refs}
    for book, chapter, matched in parse_refs(text):  # references that crept into the prose
        if matched.lower() in seen:
            continue
        seen.add(matched.lower())
        if chapter > _CHAPTERS[book]:
            problems.append(f"{matched} in the article doesn't exist: {_no_chapter(book, chapter)}")
        elif not _book_named(book, lc):
            problems.append(f"{matched} in the article isn't named in the recording; confirm the speaker used it")
    return good, problems


# ---- Transcript helpers ---------------------------------------------------------------------------------
def _norm(text: str) -> list[str]:
    return re.findall(r"[a-z0-9']+", text.lower().replace("’", "'"))


def find_quote(quote: str, segments: list[dict]) -> float | None:
    """Start of the segment where the quote begins, or None if the words aren't in the transcript in that order."""
    want = _norm(quote)
    if len(want) < 4:
        return None
    flat: list[tuple[str, float]] = [(w, float(s["start"])) for s in segments for w in _norm(s["text"])]
    words = [w for w, _ in flat]
    for i in range(len(words) - len(want) + 1):
        if words[i: i + len(want)] == want:
            return flat[i][1]
    return None


def mmss(s: float) -> str:
    s = int(s)
    return f"{s // 3600}:{s % 3600 // 60:02d}:{s % 60:02d}" if s >= 3600 else f"{s // 60:02d}:{s % 60:02d}"


def link(url: str, s: float, label: str) -> str:
    if not url:
        return label
    return f"[{label}]({url}{'&' if '?' in url else '?'}t={int(s)}s)"


def count(text: str) -> int:
    return len(re.findall(r"\S+", text))


def hold_reason(segments: list[dict], opening_s: float) -> str | None:
    """Why there is not enough to write an article from, or None. A short service is not padded."""
    words = sum(len(_norm(s["text"])) for s in segments if s["start"] >= opening_s)
    if words < MIN_MESSAGE_WORDS:
        return f"The message is only about {words} words ({MIN_MESSAGE_WORDS} are needed for a full article), so no article was written. A person decides whether to write one by hand."
    return None


# ---- Check and lay out ----------------------------------------------------------------------------------
def build(answer: dict, segments: list[dict], *, opening_s: float = 0, avoid: list[str] | None = None,
          recording_url: str = "", service_date: str = "") -> dict:
    """Returns {title, body, meta, checklist, flags, notes}. Raises ValueError when the answer is unusable."""
    transcript = " ".join(s["text"] for s in segments)
    duration = max((float(s["end"]) for s in segments), default=0.0)
    notes: list[str] = []  # what the code changed or dropped
    flags: list[str] = [f"{f['where']}: {f['issue']}".strip(": ") for f in answer.get("review_flags") or [] if f.get("issue")]

    title = " ".join(str(answer.get("title") or "").split())[:100]
    themes = [t for t in answer.get("themes") or [] if str(t.get("body") or "").strip()]
    if not title or len(themes) < THEMES[0] or not str(answer.get("opening") or "").strip():
        raise ValueError("The AI's article was incomplete")
    if len(themes) > THEMES[1]:
        notes.append(f"The AI wrote {len(themes)} teaching sections; the standard is {THEMES[0]} to {THEMES[1]}")

    # Quotes: only words really said, with the timestamp taken from where they were found, not from the AI.
    highlights, quotes, dropped_quotes = [], 0, 0
    for h in answer.get("highlights") or []:
        if not str(h.get("takeaway") or "").strip():
            continue
        at, quote = None, str(h.get("quote") or "").strip()
        if quote:
            found = find_quote(quote, segments)
            if found is None or quotes >= QUOTES:
                notes.append(f"Left out a quotation near {mmss(max(0.0, float(h.get('at') or 0)))}: " + (
                    "its words aren't in the transcript" if found is None else f"the standard allows {QUOTES} at most"))
                dropped_quotes += found is None
                quote = ""
            else:
                at, quotes = found, quotes + 1
        if at is None:
            try:
                at = float(h["at"])
            except (KeyError, TypeError, ValueError):
                at = -1
            if not 0 <= at <= duration:
                notes.append(f"A highlight's time ({mmss(max(at, 0))}) is outside the recording, so it was left without one")
                at = None
            elif at < opening_s:
                notes.append(f"A highlight at {mmss(at)} falls in the opening, before the message")
        highlights.append({"takeaway": str(h["takeaway"]).strip(), "explanation": str(h.get("explanation") or "").strip(), "at": at, "quote": quote or None})
    highlights = highlights[: HIGHLIGHTS[1]]

    chapters, last = [], -999.0
    for c in sorted(answer.get("chapters") or [], key=lambda c: float(c.get("at") or 0)):
        try:
            at, name = float(c["at"]), " ".join(str(c["title"]).split())
        except (KeyError, TypeError, ValueError):
            continue
        if name and 0 <= at <= duration and at >= opening_s and at - last >= 60:
            chapters.append({"at": round(at), "title": name[:90]})
            last = at
    chapters = chapters[: CHAPTERS[1]]

    questions = [" ".join(str(q).split()) for q in answer.get("questions") or [] if str(q).strip()][: QUESTIONS[1]]
    primary = (answer.get("primary_scripture") or "").strip()
    supporting = [s.strip() for s in answer.get("supporting_scriptures") or [] if s.strip()]
    prose = " ".join([answer.get("opening", ""), answer.get("glance", ""), answer.get("scripture_foundation", ""),
                      *(t["body"] for t in themes), *(h["explanation"] for h in highlights), answer.get("challenge", "")])
    good, scripture_problems = check_scripture([r for r in [primary, *supporting] if r], prose, transcript)
    kept = [r for r in supporting if r in good]  # a supporting passage nobody named is dropped from the list, and reported
    if primary and primary not in good:
        flags.append(f"Primary Scripture: {primary} could not be confirmed")
    excerpt_ref = answer.get("scripture_excerpt") or None

    h = {**{k: "" for k in ("opening", "glance", "scripture", "highlights", "reflection", "chapters")}, **(answer.get("headings") or {})}
    lines = [f"# {title}", ""]
    meta_line = " · ".join(x for x in [answer.get("service_type"), (answer.get("speaker") or "").strip(), service_date] if x)
    if meta_line:
        lines += [f"*{meta_line}*", ""]
    refs_line = " | ".join(r for r in [primary, *kept] if r)
    if refs_line:
        lines += [f"**Scripture:** {refs_line}", ""]
    lines += [f"## {h['opening'] or 'Opening reflection'}", "", answer["opening"].strip(), "",
              f"## {h['glance'] or 'The message at a glance'}", "", answer["glance"].strip(), ""]
    if (answer.get("central_message") or "").strip():
        lines += [f"> **Central message.** {answer['central_message'].strip()}", ""]
    lines += [f"## {h['scripture'] or 'Scripture foundation'}", ""]
    if excerpt_ref and excerpt_ref.get("text", "").strip():
        ref = re.sub(r"\s*\(?\bKJV\b\)?", "", excerpt_ref["reference"]).strip()
        lines += [f"> {excerpt_ref['text'].strip()}", f"> — {ref} (KJV)", ""]
        flags.append(f"Scripture excerpt: check the wording of {excerpt_ref['reference']} against a King James Bible")
    lines += [answer["scripture_foundation"].strip(), ""]
    for t in themes[: THEMES[1]]:
        lines += [f"## {t['heading'].strip()}", "", t["body"].strip(), ""]
    if highlights:
        lines += [f"## {h['highlights'] or 'Key revelations and teaching highlights'}", ""]
        for i, x in enumerate(highlights, 1):
            lines += [f"### {i:02d}. {x['takeaway']}", "", x["explanation"], ""]
            if x["quote"]:
                lines += [f"> “{x['quote']}”", ""]
            if x["at"] is not None:
                lines += [f"*{link(recording_url, x['at'], mmss(x['at']))} in the recording*", ""]
    if questions:
        lines += [f"## {h['reflection'] or 'Reflection and spiritual application'}", ""] + [f"- {q}" for q in questions] + [""]
        if (answer.get("challenge") or "").strip():
            lines += [f"**This week's challenge.** {answer['challenge'].strip()}", ""]
    if answer.get("continues") and (answer.get("continuation_note") or "").strip():
        lines += [f"*{answer['continuation_note'].strip()}*", ""]
    if chapters:
        lines += [f"## {h['chapters'] or 'Watch the full teaching'}", ""]
        lines += [f"- {link(recording_url, c['at'], mmss(c['at']))} — {c['title']}" for c in chapters] + [""]
    body = "\n".join(lines).strip() + "\n"

    # ---- The checklist -------------------------------------------------------------------------------
    words = count(body)
    theme_words = sum(count(t["body"]) for t in themes)
    ex_words = count(answer.get("excerpt") or "")
    low = {t.lower() for t in avoid or []}
    for w in sorted(low):
        if re.search(rf"(?<!\w){re.escape(w)}(?!\w)", body, re.I):
            flags.append(f"Uses \"{w}\", a word the brand voice avoids")
    spoken = " ".join(_norm(transcript))
    for m in QUOTED_RE.finditer(prose):
        term = " ".join(_norm(m.group(1)))
        if term and f" {term} " not in f" {spoken} ":
            flags.append(f"The article puts '{m.group(1)}' in quotation marks but those words aren't in the transcript")
    dup = _near_duplicates([x["takeaway"] for x in highlights])
    stretch = []
    if not BODY_WORDS[0] <= words <= BODY_WORDS[1]:
        stretch.append(f"The article is {words} words; the target is {BODY_WORDS[0]} to {BODY_WORDS[1]}. A short or dense teaching is not padded or cut to fit")
    if not 500 <= theme_words <= 900:
        stretch.append(f"The teaching sections total {theme_words} words (target 500 to 900)")
    if not HIGHLIGHTS[0] <= len(highlights) <= HIGHLIGHTS[1]:
        stretch.append(f"{len(highlights)} highlights (the standard is {HIGHLIGHTS[0]} to {HIGHLIGHTS[1]})")
    if not QUESTIONS[0] <= len(questions) <= QUESTIONS[1]:
        stretch.append(f"{len(questions)} reflection questions (the standard is {QUESTIONS[0]} to {QUESTIONS[1]})")
    meta_problems = []
    if not EXCERPT_WORDS[0] <= ex_words <= EXCERPT_WORDS[1]:
        meta_problems.append(f"the excerpt is {ex_words} words (30 to 50)")
    if not (answer.get("speaker") or "").strip():
        meta_problems.append("the speaker isn't named in the recording; add the verified speaker")
    if not service_date:
        meta_problems.append("the service date is not set")
    if not primary:
        meta_problems.append("no primary Scripture")
    chapter_problem = None if len(chapters) >= CHAPTERS[0] else f"only {len(chapters)} usable chapter timestamps (the standard is {CHAPTERS[0]} to {CHAPTERS[1]})"
    if chapter_problem:
        flags.append(chapter_problem)
    if not recording_url:
        flags.append("No recording link: the video and chapter links need the YouTube address")
    if answer.get("continues"):
        notes.append("The speaker says the teaching continues, so the article is written without a final conclusion")

    def item(text: str, status: str, detail: str = "") -> dict:
        return {"text": text, "status": status, "detail": detail}  # status: pass (a machine verified it), flag (a problem), person (needs eyes)

    checklist = [
        item("The central message accurately reflects the original teaching.", "person", "Read it against the recording."),
        item("All scriptural references have been verified.", "flag" if scripture_problems else "person",
             "; ".join(scripture_problems) or "Every reference exists and its book is named in the recording. Check verse wording and numbers against a Bible."),
        item("No unsupported theological claims have been introduced.", "person", "A person judges doctrine; the AI was told to use only the transcript."),
        item("Direct quotations and speaker attributions are accurate.", "flag" if dropped_quotes else "pass",
             (f"{dropped_quotes} quotation(s) were left out because they weren't found in the transcript. " if dropped_quotes else "")
             + (f"{quotes} quotation(s) kept, each found word for word in the transcript." if quotes else "No direct quotations are used.")),
        item("The article reads naturally as a standalone teaching.", "flag" if stretch else "person", "; ".join(stretch) or "Sizes are within the standard. Read it as a visitor would."),
        item("Teaching highlights add value without duplicating the main body.", "flag" if dup else "person", dup or "Highlights are distinct from each other. Compare them with the sections."),
        item("Reflection questions follow from the original message.", "person", ""),
        item("Video timestamps correspond to the correct segments.", "flag" if chapter_problem else "person",
             chapter_problem or "Every timestamp is inside the recording and quotes were found at theirs. Spot-check the chapter titles."),
        item("Series information and related links are accurate.", "person", "No series or related links were added; add them only when confirmed."),
        item("The article contains no unresolved transcription ambiguities.", "flag" if flags else "person",
             f"{len(flags)} point(s) to review." if flags else "None noticed. Read names and numbers."),
        item("The title, excerpt, and metadata are publication-ready.", "flag" if meta_problems else "person", "; ".join(meta_problems) or "Complete. Read them once."),
        item("A human editor has approved the final version.", "person", "Approve it in the app. Nothing is published until then."),
    ]
    meta = {
        "excerpt": " ".join(str(answer.get("excerpt") or "").split()), "service_type": answer.get("service_type"),
        "speaker": (answer.get("speaker") or "").strip() or None, "service_date": service_date or None,
        "primary_scripture": primary or None, "supporting_scriptures": kept, "series": None, "series_part": None,
        "recording_url": recording_url or None, "chapters": chapters, "topics": [str(t) for t in answer.get("topics") or []][:6],
        "review_status": "pending", "continues": bool(answer.get("continues")), "words": words,
    }
    for p in scripture_problems:
        if p not in flags:
            flags.append(p)
    for p in meta_problems:
        flags.append(f"Metadata: {p}")
    return {"title": title, "body": body, "meta": meta, "checklist": checklist, "flags": list(dict.fromkeys(flags)), "notes": notes}


def _near_duplicates(items: list[str]) -> str:
    sets = [set(_norm(t)) for t in items]
    for i in range(len(sets)):
        for j in range(i + 1, len(sets)):
            small = min(len(sets[i]), len(sets[j])) or 1
            if len(sets[i] & sets[j]) / small > 0.8:
                return f"Highlights {i + 1} and {j + 1} say nearly the same thing"
    return ""
