"""Website posts from a recorded service, to the R.O.R.E. standard in docs/SERMON-ARTICLE-STANDARD.md.

A post is a short, curated take on the message: the big idea, a few takeaways, one verse, one step for the week, and the
video. The AI answers in JSON (`SCHEMA`); this code lays out the Markdown and checks what a machine can check (quotes
really said, Scripture references that exist and were named, words in quotation marks that were said, chapter times).
Anything it cannot verify is left for a person. Nothing here approves or publishes anything.

The video link does not exist yet when the post is written (the video is scheduled later), so the text keeps two
placeholders, `{{video}}` and `{{t:SECONDS}}`, in `data.ai.article.template`; core fills them in once the YouTube video
exists (videolink.py). `body` is the same text without links.
"""

from __future__ import annotations

import json
import re
from typing import Any

REVISIONS = 3  # rewrites the AI gets to fix what the checks found
MIN_MESSAGE_WORDS = 1500  # about ten minutes of speech: less than this is held for a person, never padded
BODY_WORDS = (200, 550)
EXCERPT_WORDS = (25, 50)
TAKEAWAYS, QUESTIONS, CHAPTERS, QUOTES = (3, 6), (0, 2), (3, 6), 2
SERVICE_TYPES = ["Bible Study", "Praise & Worship", "Special Service"]
VIDEO = "{{video}}"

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
        "big_idea": {"type": "string"},
        "takeaways": {
            "type": "array",
            "items": {"type": "object",
                      "properties": {"heading": {"type": "string"}, "text": {"type": "string"}, "quote": _STR_OR_NULL,
                                     "evidence": {"type": "string"}, "evidence_at": {"type": "number"}},
                      "required": ["heading", "text", "quote", "evidence", "evidence_at"], "additionalProperties": False},
        },
        "verse": {
            "type": ["object", "null"],
            "properties": {"reference": {"type": "string"}, "text": {"type": "string"}},
            "required": ["reference", "text"],
            "additionalProperties": False,
        },
        "question": _STR_OR_NULL,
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
                 "continuation_note", "big_idea", "takeaways", "verse", "question", "challenge", "chapters", "review_flags"],
    "additionalProperties": False,
}

SYSTEM = """You write a short website post from the transcript of a recorded service of {org}: the highlights of the message, quick things to remember. It is not a transcript, a summary of every point, or a study paper. A reader should finish it in two minutes, remember the message, and want to watch the video. A person reviews, edits and approves it before anything is published, so be faithful rather than clever.
Write in the third person as a warm editor, in plain words, short sentences, for any adult reader.

Answer with JSON only. What each field is:
- title: under 70 characters, about the message itself. excerpt: 25 to 45 words for archive pages.
- service_type: Bible Study, Praise & Worship or Special Service. speaker: only if the transcript says who is teaching, otherwise null. Never guess a name.
- primary_scripture / supporting_scriptures: references such as "Colossians 3:1", only passages the speaker reads or names. At most 3 supporting.
- topics: 3 to 5 short themes. continues: true if the speaker says the teaching carries on in another session; then continuation_note is one sentence saying the study continues (what the speaker says comes next), otherwise null.
- big_idea: the message in 2 or 3 sentences, 40 to 70 words.
- takeaways: 4 to 6 things to remember, in the order the message makes them. heading is 3 to 8 words. text is one or two sentences (under 40 words) in the speaker's own terms. Name a Bible passage in a takeaway only if the speaker named it. evidence is the words in the transcript that support the takeaway, copied from the transcript (one or two sentences), and evidence_at is the second where they start; a takeaway you cannot support from the transcript must not be written. quote is a sentence copied word for word from the transcript, or null; use at most 2 quotes in all, only ones worth keeping.
- verse: the one verse to remember, with its wording copied from where the speaker read it aloud in the transcript (fix only obvious mishearings), or null if the speaker did not read one in full.
- question: one question to think about this week, or null. challenge: one practical step for the week, one or two sentences.
- chapters: 3 to 6 video chapters. at is seconds from the transcript timestamps; title is under 8 words. The first is near the start of the message.
- review_flags: everything a person must check: a name you could not hear clearly, an unclear or incomplete statement, a doubtful transcription, an ambiguous Scripture reference, anything prophetic or doctrinally sensitive. Say where and what. Use [] only if there is truly nothing.

Rules:
1. Keep the speaker's meaning, terms and positions. Never replace them with a more conventional view.
2. Quotation marks are only for words the speaker said, copied exactly. Everything else is plain explanation.
3. Never invent a Bible reference, story, name, date or claim. Use only what the transcript says. When the speaker paraphrases Scripture, do not present it as verbatim Scripture.
4. Keep the speaker's ministry language (for example spiritual operation, the secret place, the realms of God, the deeper things of God).
5. Never guess at missing or unclear words: put them in review_flags.
6. If the speaker says the teaching continues, do not write a final conclusion.
The transcript came from speech recognition, so fix obvious mishearings in what you write, but never inside a quote.
7. Leave out of the post anything that depends on a passage you could not hear clearly, rather than writing it and flagging it. Use review_flags only for something that stays in the post."""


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


def count(text: str) -> int:
    return len(re.findall(r"\S+", text))


def hold_reason(segments: list[dict], opening_s: float) -> str | None:
    """Why there is not enough to write an article from, or None. A short service is not padded."""
    words = sum(len(_norm(s["text"])) for s in segments if s["start"] >= opening_s)
    if words < MIN_MESSAGE_WORDS:
        return f"The message is only about {words} words ({MIN_MESSAGE_WORDS} are needed for a full article), so no article was written. A person decides whether to write one by hand."
    return None


# ---- Check and lay out ----------------------------------------------------------------------------------
_T = re.compile(r"\{\{t:(\d+)\}\}")
DATE = "{{date}}"


def render(template: str, url: str = "", date: str = "") -> str:
    """The post with its placeholders filled in. Without a video address the video line goes and times stay plain text;
    without a date the date goes."""
    template = template.replace(f" · {DATE}", f" · {date}" if date else "").replace(DATE, date)
    if not url:
        template = re.sub(r"\n{3,}", "\n\n", "\n".join(line for line in template.split("\n") if VIDEO not in line))
        return _T.sub(lambda m: mmss(int(m.group(1))), template)
    sep = "&" if "?" in url else "?"
    return _T.sub(lambda m: f"[{mmss(int(m.group(1)))}]({url}{sep}t={m.group(1)}s)", template.replace(VIDEO, url))


def said_in(text: str, segments: list[dict], ratio: float = 0.85) -> bool:
    """Whether the words appear, in order, in the transcript, allowing for the odd word speech recognition changed."""
    want = _norm(text)
    if len(want) < 4:
        return False
    words = [w for s in segments for w in _norm(s["text"])]
    need = ratio * len(want)
    for i, w in enumerate(words):
        if w != want[0]:
            continue
        j, hit = i, 0
        for x in want:
            k = j
            while k < min(len(words), j + 6) and words[k] != x:  # skips up to five words (fillers, a changed word)
                k += 1
            if k < min(len(words), j + 6):
                hit, j = hit + 1, k + 1
        if hit >= need and j - i <= 2 * len(want) + 6:
            return True
    return False


def build(answer: dict, segments: list[dict], *, opening_s: float = 0, avoid: list[str] | None = None,
          service_date: str = "", default_speaker: str = "") -> dict:
    """Returns {title, body, template, meta, checklist, flags, issues, notes}. `issues` are what the AI can fix when it is
    asked to revise; `flags` are what a person is told to look at. Raises ValueError when the answer is unusable."""
    transcript = " ".join(s["text"] for s in segments)
    duration = max((float(s["end"]) for s in segments), default=0.0)
    notes: list[str] = []  # what the code changed or dropped
    issues: list[str] = [f"{f['where']}: {f['issue']}".strip(": ") for f in answer.get("review_flags") or [] if f.get("issue")]
    ai_flags = len(issues)

    title = " ".join(str(answer.get("title") or "").split())[:100]
    big_idea = str(answer.get("big_idea") or "").strip()
    takeaways, quotes, dropped_quotes, unsupported = [], 0, 0, 0
    for t in answer.get("takeaways") or []:
        text, head = str(t.get("text") or "").strip(), " ".join(str(t.get("heading") or "").split())
        if not text or not head:
            continue
        if not said_in(str(t.get("evidence") or ""), segments, 0.8):
            unsupported += 1
            issues.append(f"The takeaway \"{head}\" has no supporting words that are really in the transcript; support it with words the speaker said, or remove it")
        quote = str(t.get("quote") or "").strip()
        if quote:  # only words really said, and no more than the standard allows
            if find_quote(quote, segments) is None or quotes >= QUOTES:
                gone = find_quote(quote, segments) is None
                notes.append("Left out a quotation: " + ("its words aren't in the transcript" if gone else f"the standard allows {QUOTES} at most"))
                dropped_quotes += gone
                quote = ""
            else:
                quotes += 1
        takeaways.append({"heading": head.rstrip("."), "text": text, "quote": quote or None})
    if not title or not big_idea or len(takeaways) < TAKEAWAYS[0]:
        raise ValueError("The AI's post was incomplete")
    takeaways = takeaways[: TAKEAWAYS[1]]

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
    if len(chapters) < CHAPTERS[0]:
        issues.append(f"Only {len(chapters)} video chapters have a time inside the message; give {CHAPTERS[0]} to {CHAPTERS[1]}, at least a minute apart, using times from the transcript")

    primary = (answer.get("primary_scripture") or "").strip()
    supporting = [s.strip() for s in answer.get("supporting_scriptures") or [] if s.strip()][:3]
    verse = answer.get("verse") or None
    verse_ref = re.sub(r"\s*\(?\bKJV\b\)?", "", verse["reference"]).strip() if verse and verse.get("text", "").strip() else ""
    verse_ok = bool(verse_ref) and said_in(verse["text"], segments, 0.85)
    if verse_ref and not verse_ok:
        issues.append(f"The verse text for {verse_ref} isn't what the speaker read in the transcript; copy the wording as read aloud, or use null")
        verse_ref = ""
    prose = " ".join([big_idea, *(t["text"] for t in takeaways), answer.get("question") or "", answer.get("challenge") or ""])
    to_check = [r for r in dict.fromkeys([primary, *supporting, verse_ref]) if r]
    good, scripture_problems = check_scripture(to_check, prose, transcript)
    kept = [r for r in supporting if r in good]  # a supporting passage nobody named is dropped from the list
    if primary and primary not in good:
        scripture_problems.append(f"Primary Scripture: {primary} could not be confirmed")
    issues += [p for p in scripture_problems if p not in issues]

    spoken = " ".join(_norm(transcript))
    quoted_words = 0
    for m in QUOTED_RE.finditer(prose):
        term = " ".join(_norm(m.group(1)))
        if term and f" {term} " not in f" {spoken} ":
            issues.append(f"The post puts '{m.group(1)}' in quotation marks but those words aren't in the transcript; remove the quotation marks or use the speaker's words")
            quoted_words += 1

    speaker = (answer.get("speaker") or "").strip()
    speaker_note = ""
    if not speaker and default_speaker:
        speaker, speaker_note = default_speaker, "taken from Brand voice (usually preaches); the recording doesn't name the speaker"
    lines = [f"# {title}", ""]
    meta_line = " · ".join(x for x in [answer.get("service_type"), speaker, service_date or DATE] if x)
    lines += [f"*{meta_line}*", "", big_idea, "", "## Remember this", ""]
    for t in takeaways:
        lines += [f"- **{t['heading']}.** {t['text']}"]
        if t["quote"]:
            lines += [f"  > “{t['quote']}”"]
    lines += [""]
    if verse_ref:
        lines += ["## Verse to remember", "", f"> {verse['text'].strip()}", f"> — {verse_ref}", ""]
    question, challenge = (answer.get("question") or "").strip(), (answer.get("challenge") or "").strip()
    if question or challenge:
        lines += ["## This week", ""] + ([question, ""] if question else []) + ([f"**Try this:** {challenge}", ""] if challenge else [])
    lines += ["## Watch the full message", "", VIDEO, ""]
    lines += [f"- {{{{t:{c['at']}}}}} — {c['title']}" for c in chapters] + ([""] if chapters else [])
    if answer.get("continues") and (answer.get("continuation_note") or "").strip():
        lines += [f"*{answer['continuation_note'].strip()}*", ""]
        notes.append("The speaker says the teaching continues, so the post has no final conclusion")
    template = "\n".join(lines).strip() + "\n"
    body = render(template, "", service_date)

    for w in sorted({t.lower() for t in avoid or []}):
        if re.search(rf"(?<!\w){re.escape(w)}(?!\w)", body, re.I):
            issues.append(f"The post uses \"{w}\", a word the brand voice avoids; use another word")
    words, ex_words = count(body), count(answer.get("excerpt") or "")
    if not EXCERPT_WORDS[0] <= ex_words <= EXCERPT_WORDS[1]:
        issues.append(f"The summary (excerpt) is {ex_words} words; make it {EXCERPT_WORDS[0]} to {EXCERPT_WORDS[1]}")
    if not BODY_WORDS[0] <= words <= BODY_WORDS[1]:
        issues.append(f"The post is {words} words; it should be {BODY_WORDS[0]} to {BODY_WORDS[1]}")
    if not primary:
        issues.append("Give the main Scripture the message is built on")
    people = []  # what only a person can supply
    if not speaker:
        people.append("the speaker isn't named in the recording and none is set in Brand voice")
    flags = list(dict.fromkeys(issues + [f"Details: {p}" for p in people]))

    def item(text: str, status: str, detail: str = "") -> dict:
        return {"text": text, "status": status, "detail": detail}  # pass (a machine verified it) | flag | person | wait

    sc = [i for i in issues if "Scripture" in i or "isn't named" in i or "doesn't exist" in i or "verse text" in i or "isn't a reference" in i]
    rest = [i for i in issues if i not in sc and "quotation marks" not in i]
    details_bad = [i for i in issues if i.startswith(("The summary", "The post is", "Give the main", "Only "))] + people
    checklist = [
        item("It matches what was taught.", "flag" if unsupported else "pass",
             "A takeaway isn't backed by the transcript." if unsupported else "Every takeaway points to words the speaker really said (checked against the transcript)."),
        item("Bible references are right.", "flag" if sc else "pass",
             "; ".join(sc) or ("Each reference exists, its book is named in the recording" + (", and the verse is as the speaker read it." if verse_ok else "."))),
        item("Quotes and quoted words were really said.", "flag" if dropped_quotes or quoted_words else "pass",
             "Some wording didn't match the transcript." if dropped_quotes or quoted_words else
             (f"{quotes} quotation(s), each found word for word." if quotes else "No direct quotations.")),
        item("Names and unclear spots are settled.", "flag" if ai_flags or [i for i in rest if i not in details_bad] else "pass",
             "; ".join(i for i in rest if i not in details_bad)[:600] or "Nothing in the post depends on a passage that was hard to hear."),
        item("Title, summary, speaker and date are right.", "flag" if details_bad else ("wait" if not service_date else "pass"),
             "; ".join(details_bad) or ("The date is added when the video is scheduled." + (f" Speaker {speaker_note}." if speaker_note else "")
                                         if not service_date else (f"Speaker {speaker_note}." if speaker_note else "Complete."))),
        item("The YouTube video is linked.", "wait", "Added automatically once the video is scheduled on YouTube."),
        item("A person has approved it.", "person", "Approve it in the app. Nothing is published until then."),
    ]
    meta = {
        "excerpt": " ".join(str(answer.get("excerpt") or "").split()), "service_type": answer.get("service_type"),
        "speaker": speaker or None, "service_date": service_date or None,
        "primary_scripture": primary or None, "supporting_scriptures": kept, "verse": verse_ref or None, "chapters": chapters,
        "topics": [str(t) for t in answer.get("topics") or []][:5], "review_status": "pending",
        "continues": bool(answer.get("continues")), "words": words, "video": None, "template": template,
    }
    return {"title": title, "body": body, "template": template, "meta": meta, "checklist": checklist, "flags": flags,
            "issues": issues, "notes": notes}


def revise_prompt(prompt: str, previous: dict, issues: list[str]) -> str:
    """Asks the AI to fix what the checks found, keeping everything that passed."""
    listed = "\n".join(f"- {i}" for i in issues)
    return (f"{prompt}\n\nYou already wrote this post:\n{previous_json(previous)}\n\nChecking it against the transcript found these problems:\n{listed}\n\n"
            "Write the whole post again as JSON with every problem fixed. Keep what was fine. Fix a problem by removing or rewording the "
            "text that causes it, never by explaining it; use review_flags only for something that stays in the post.")


def previous_json(answer: dict) -> str:
    return json.dumps(answer, ensure_ascii=False)
