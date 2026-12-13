"""AI drafts add-on: turns a recording's transcript into drafts a person approves.

Takes the job kind `draft` (core queues one when a transcript finishes, or when someone taps "Write drafts").
It reads the transcript through the core API, asks the AI provider a person chose in Add-ons › AI drafts, and
writes back, as drafts only:
  - one post for the full video: the best title, a description, and the other title ideas beside it;
  - one post per clip moment: a caption, with the moment's start, end and the words said;
  - quote posts: a line said word for word in the message, with a caption (the app makes its picture);
  - a midweek reminder for the next service, whose day and time core sends with the job.
It can never approve anything; core has no approval scope for add-ons.

  URPOST_URL=https://core.example URPOST_ADDON_TOKEN=upa_... python drafts_addon.py

Give its key the scopes jobs.work, media.read and drafts.create, and the kind `draft`. Run from core's
compose.yaml it needs no key by hand: Add-ons › AI drafts › Turn on writes one to URPOST_ADDON_TOKEN_FILE.
The AI key is set in the app and kept sealed in core; this add-on reads it when it works and never logs it.
"""

from __future__ import annotations

import json
import os
import re
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any, Protocol

import httpx

import article

WORKER = os.environ.get("URPOST_WORKER_NAME") or os.environ.get("HOSTNAME") or "AI drafts"

KIND = "draft"
PARTS = ("video", "clips", "post", "quotes", "reminder")  # what a draft job can write; the request names which
MAX_TRANSCRIPT_CHARS = 400_000  # about a four-hour service; longer ones are refused rather than cut silently
CLIP_MIN_S, CLIP_MAX_S = 10, 90
QUOTE_MIN_WORDS, QUOTE_MAX_WORDS, QUOTE_MAX_CHARS = 5, 40, 240  # a line that fits on a picture and still says something
QUOTES_MAX = 3
CAPTION_MAX = 600

SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "titles": {"type": "array", "items": {"type": "string"}},
        "description": {"type": "string"},
        "clips": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "start": {"type": "number"},
                    "end": {"type": "number"},
                    "quote": {"type": "string"},
                    "caption": {"type": "string"},
                },
                "required": ["start", "end", "quote", "caption"],
                "additionalProperties": False,
            },
        },
    },
    "required": ["titles", "description", "clips"],
    "additionalProperties": False,
}

SYSTEM = """You write first drafts for {org}'s media team from the transcript of a recorded service or message.
A person reads, edits and approves everything you write before anything is published, so be accurate rather than clever.

Answer with JSON only, with these fields:
- titles: 3 to 5 title ideas for the full video, best first. Under 70 characters each. Clear and warm; no clickbait, no ALL CAPS, no emoji.
- description: the video description, 2 to 4 short paragraphs in plain words: what the message is about, the main points in the order they come, and an invitation to watch. At most 3 hashtags, at the end, and only if they fit.
- clips: 3 to 5 moments that stand on their own as short clips, each 20 to 60 seconds long. start and end are seconds from the transcript's timestamps. quote is the most striking sentence said in that moment, copied word for word from the transcript. caption is the social post for that clip: a first line that makes someone stop, then one or two sentences; under 300 characters.

Rules:
- Use only what the transcript says. Never invent quotes, stories, names, dates or Bible references.
- Only mention a Bible passage if the transcript names it.
- Don't name the speaker unless the transcript does.
- The transcript was made by speech recognition, so fix obvious mishearings in what you write, but never in quote."""


def extras_schema(parts: list[str]) -> dict[str, Any]:
    """The answer for quote posts and the reminder: only the fields asked for, so strict schemas stay strict."""
    props: dict[str, Any] = {}
    if "quotes" in parts:
        props["quotes"] = {"type": "array", "items": {"type": "object", "properties": {
            "quote": {"type": "string"}, "start": {"type": "number"}, "caption": {"type": "string"}},
            "required": ["quote", "start", "caption"], "additionalProperties": False}}
    if "reminder" in parts:
        props["reminder"] = {"type": "object", "properties": {"text": {"type": "string"}, "hook": {"type": "string"}},
                             "required": ["text", "hook"], "additionalProperties": False}
    return {"type": "object", "properties": props, "required": list(props), "additionalProperties": False}


EXTRAS = """You write social posts for {org}'s media team from the transcript of a recorded service or message.
A person reads, edits and approves everything you write before anything is published, so be accurate rather than clever.

Answer with JSON only.{asks}

Rules:
- Use only what the transcript and the facts below say. Never invent quotes, stories, names, dates, times or Bible references.
- Don't name the speaker unless the transcript does.
- A quote is copied word for word from the transcript; you may only trim words from its start or end."""

ASK_QUOTES = """
- quotes: the 2 or 3 most striking single lines from the message, each one a complete thought someone would share on its own. quote: {min_w} to {max_w} words, copied word for word. start: the time (seconds) of the transcript line it comes from. caption: the post that goes with the quote picture, one to three short sentences that add context or a question to think about, under 300 characters, no hashtags."""

ASK_REMINDER = """
- reminder: a short midweek post that invites people to the next service. text: two to four short sentences: one idea from this message as a hook, then the invitation with the day and time given below, then a warm close. Under 400 characters, no hashtags. hook: the idea from the message it opens with, in a few words. {when}"""


class AIError(Exception):
    def __init__(self, message: str, retry: bool = True) -> None:
        super().__init__(message)
        self.retry = retry


class Writer(Protocol):
    name: str

    def write(self, system: str, prompt: str, schema: dict[str, Any] | None = None) -> str:
        """Returns the model's JSON answer as text, to `schema` (the drafts package when none is given)."""


# ---- Providers ------------------------------------------------------------------------------------------
class AnthropicWriter:
    """Claude, through the official SDK. Structured output keeps the answer to the schema."""

    def __init__(self, api_key: str, model: str, client: Any = None) -> None:
        self.name, self.model = f"anthropic:{model}", model
        if client is None:
            try:
                import anthropic  # type: ignore[import-not-found]
            except ImportError as e:
                raise AIError("The anthropic package isn't installed on this add-on", retry=False) from e
            client = anthropic.Anthropic(api_key=api_key, max_retries=2)
        self.client = client

    def write(self, system: str, prompt: str, schema: dict[str, Any] | None = None) -> str:
        try:
            with self.client.beta.messages.stream(
                model=self.model, max_tokens=16000, system=system,
                messages=[{"role": "user", "content": prompt}],
                output_config={"effort": "medium", "format": {"type": "json_schema", "schema": schema or SCHEMA}},
                # a declined request is retried on the fallback model Anthropic picks for that kind of refusal
                betas=["server-side-fallback-2026-07-01"], fallbacks="default",
            ) as stream:
                msg = stream.get_final_message()
        except Exception as e:  # noqa: BLE001  the SDK's typed errors all carry status_code when they came from the API
            status = getattr(e, "status_code", None)
            if status in (400, 401, 403, 404):
                raise AIError(f"Anthropic refused the request ({status}). Check the AI key and model in Add-ons › AI drafts.", retry=False) from e
            raise AIError(f"Couldn't reach Anthropic ({type(e).__name__})") from e
        if msg.stop_reason == "refusal":
            raise AIError("The AI declined to write drafts for this recording", retry=False)
        if msg.stop_reason == "max_tokens":
            raise AIError("The AI's answer was cut off", retry=False)
        text = "".join(b.text for b in msg.content if getattr(b, "type", "") == "text")
        if not text.strip():
            raise AIError("The AI returned an empty answer")
        return text


class OpenAIWriter:
    """OpenAI's Chat Completions API, or a server that speaks it (base_url)."""

    def __init__(self, api_key: str, model: str, base_url: str = "", transport: httpx.BaseTransport | None = None) -> None:
        self.compatible = bool(base_url)
        self.name, self.model = f"{'compatible' if base_url else 'openai'}:{model}", model
        self.http = httpx.Client(base_url=base_url or "https://api.openai.com/v1", transport=transport, timeout=600,
                                 headers={"Authorization": f"Bearer {api_key}"})

    def write(self, system: str, prompt: str, schema: dict[str, Any] | None = None) -> str:
        body: dict[str, Any] = {"model": self.model, "messages": [{"role": "system", "content": system}, {"role": "user", "content": prompt}]}
        if self.compatible:
            body["max_tokens"] = 8000
            body["response_format"] = {"type": "json_object"}
        else:  # reasoning models count hidden thinking against this limit, so it is generous
            body["max_completion_tokens"] = 32000
            body["response_format"] = {"type": "json_schema", "json_schema": {"name": "article" if schema else "drafts", "schema": schema or SCHEMA, "strict": True}}
        try:
            r = self.http.post("/chat/completions", json=body)
        except httpx.HTTPError as e:
            raise AIError(f"Couldn't reach the AI provider ({type(e).__name__})") from e
        if r.status_code in (400, 401, 403, 404):
            raise AIError(f"The AI provider refused the request ({r.status_code}). Check the AI key and model in Add-ons › AI drafts.", retry=False)
        if r.status_code >= 300:
            raise AIError(f"The AI provider answered {r.status_code}")
        choice = (r.json().get("choices") or [{}])[0]
        if choice.get("finish_reason") == "length":
            raise AIError("The AI's answer was cut off", retry=False)
        text = (choice.get("message") or {}).get("content") or ""
        if not text.strip():
            raise AIError("The AI returned an empty answer")
        return text


def make_writer(settings: dict) -> Writer:
    provider, model, key = settings.get("provider"), settings.get("model") or "", settings.get("api_key") or ""
    if provider == "anthropic":
        return AnthropicWriter(key, model)
    if provider in ("openai", "compatible"):
        return OpenAIWriter(key, model, (settings.get("base_url") or "") if provider == "compatible" else "")
    raise AIError("Choose an AI provider in Add-ons › AI drafts", retry=False)


def ready(settings: dict) -> bool:
    return bool(settings.get("provider") and settings.get("model") and settings.get("api_key"))


# ---- The drafts -----------------------------------------------------------------------------------------
def clock(s: float) -> str:
    s = int(s)
    return f"{s // 3600}:{s % 3600 // 60:02d}:{s % 60:02d}" if s >= 3600 else f"{s // 60}:{s % 60:02d}"


def transcript_text(segments: list[dict]) -> str:
    return "\n".join(f"[{clock(s['start'])}] {s['text']}" for s in segments if s.get("text"))


def _words(text: str) -> str:
    return " ".join(re.findall(r"[a-z0-9']+", text.lower().replace("’", "'")))


def check(answer: dict, segments: list[dict], opening_s: float = 0, avoid: list[str] | None = None) -> tuple[list[str], str, list[dict], list[str]]:
    """Keeps only what holds up: titles that fit YouTube, clips inside the message whose quote was really said.
    Words the brand avoids are flagged for the person reviewing, not silently rewritten."""
    notes: list[str] = []
    titles: list[str] = []
    for t in answer.get("titles") or []:
        t = " ".join(str(t).split()).strip(' "')
        if t and len(t) <= 100 and t.lower() not in (x.lower() for x in titles):
            titles.append(t)
    titles = titles[:5]
    description = str(answer.get("description") or "").strip()[:5000]
    if not titles or not description:
        raise AIError("The AI's answer had no title or description")
    duration = max((s["end"] for s in segments), default=0.0)
    clips: list[dict] = []
    for c in answer.get("clips") or []:
        try:
            start, end = float(c["start"]), float(c["end"])
        except (KeyError, TypeError, ValueError):
            continue
        quote, caption = str(c.get("quote") or "").strip(), str(c.get("caption") or "").strip()[:2200]
        if not caption or start < 0 or end > duration + 2 or not CLIP_MIN_S <= end - start <= CLIP_MAX_S:
            notes.append(f"Left out a clip at {clock(max(0.0, start))}: its times don't fit the recording")
            continue
        if start < opening_s:
            notes.append(f"Left out a clip at {clock(start)}: it's in the opening, before the message")
            continue
        said = _words(" ".join(s["text"] for s in segments if s["end"] >= start - 10 and s["start"] <= end + 10))
        if quote and _words(quote) not in said:
            notes.append(f"Left out a clip at {clock(start)}: its quote isn't in the transcript there")
            continue
        clips.append({"start": round(start, 2), "end": round(end, 2), "quote": quote, "caption": caption})
    clips = clips[:5]
    for w in avoid or []:
        pat = re.compile(rf"(?<!\w){re.escape(w)}(?!\w)", re.I)
        where = [name for name, text in [("the description", description), *((f"clip at {clock(c['start'])}", c["caption"]) for c in clips),
                                         *(("a title", t) for t in titles)] if pat.search(text)]
        if where:
            notes.append(f"Uses \"{w}\", a word the brand voice avoids, in {', '.join(dict.fromkeys(where))}")
    return titles, description, clips, notes


def check_extras(answer: dict, segments: list[dict], opening_s: float = 0, avoid: list[str] | None = None,
                 when: str = "") -> tuple[list[dict], dict | None, list[str]]:
    """Quote posts keep only lines really said in the message (word for word, a sensible length); the reminder is kept
    to a short post, and when no service time was given it must leave a gap for it rather than make one up."""
    notes: list[str] = []
    said_all = [(s["start"], s["end"], f" {_words(s['text'])} ") for s in segments if s["start"] >= opening_s]
    whole = " " + " ".join(t.strip() for *_, t in said_all) + " "
    quotes: list[dict] = []
    for q in answer.get("quotes") or []:
        if not isinstance(q, dict):
            continue
        text = " ".join(str(q.get("quote") or "").split()).strip(' "“”')
        caption = str(q.get("caption") or "").strip()[:CAPTION_MAX]
        n = len(text.split())
        if not text or not QUOTE_MIN_WORDS <= n <= QUOTE_MAX_WORDS or len(text) > QUOTE_MAX_CHARS:
            notes.append(f"Left out a quote: \"{text[:40]}…\" is too long or too short for a picture" if text else "Left out an empty quote")
            continue
        w = f" {_words(text)} "
        if not w.strip() or w not in whole:
            notes.append(f"Left out a quote: \"{text[:40]}\" isn't word for word in the message")
            continue
        try:
            start = float(q.get("start"))
        except (TypeError, ValueError):
            start = -1.0
        # The line's real time: the one it says, if the words are there, else wherever they are.
        hit = next((a for a, b, t in said_all if a - 15 <= start <= b + 15 and w in t), None)
        if hit is None:
            hit = next((a for a, b, t in said_all if w in t), None)
        if hit is None:  # said across two lines: keep the time the AI gave, inside the message
            hit = max(start, opening_s)
        if any(f" {_words(x['quote'])} " == w for x in quotes):
            continue
        quotes.append({"quote": text, "start": round(float(hit), 2), "caption": caption})
    quotes = quotes[:QUOTES_MAX]
    reminder = None
    r = answer.get("reminder")
    if isinstance(r, dict) and str(r.get("text") or "").strip():
        text = str(r["text"]).strip()[:CAPTION_MAX]
        if not when and not re.search(r"\[[^\]]{2,40}\]", text):
            notes.append("The reminder names no service time; add it before approving")
        reminder = {"text": text, "hook": str(r.get("hook") or "").strip()[:120]}
    for w in avoid or []:
        pat = re.compile(rf"(?<!\w){re.escape(w)}(?!\w)", re.I)
        hits = [*(("a quote post", x["caption"]) for x in quotes), *((("the reminder", reminder["text"]),) if reminder else ())]
        where = [name for name, text in hits if pat.search(text)]
        if where:
            notes.append(f"Uses \"{w}\", a word the brand voice avoids, in {', '.join(dict.fromkeys(where))}")
    return quotes, reminder, notes


def write_extras(client: httpx.Client, job: dict, writer: Writer, org_name: str, info: dict, segments: list[dict],
                 voice: dict, base: dict, parts: list[str], made: list[int]) -> dict:
    """Quote posts (a line said in the message, with a caption; the picture is made in the app) and a midweek reminder
    for the next service. Drafts like the rest; nothing here is approved or scheduled."""
    payload = job.get("payload") or {}
    nxt = payload.get("next_service") or {}
    when = str(nxt.get("words") or "").strip()
    want = [p for p in ("quotes", "reminder") if p in parts]
    asks = (ASK_QUOTES.format(min_w=QUOTE_MIN_WORDS, max_w=QUOTE_MAX_WORDS) if "quotes" in want else "") + (
        ASK_REMINDER.format(when=f"The next service: {when}." if when else
                            "No date or time for the next service was given: write [day and time] where it goes.") if "reminder" in want else "")
    system = EXTRAS.format(org=org_name or "the organization", asks=asks)
    if voice.get("structure"):
        system += f"\n\nService structure: {voice['structure']} Quotes come from the message only."
    if voice.get("block"):
        system += f"\n\n{voice['block']}"
    opening = voice.get("opening_s") or 0
    message = [s for s in segments if s["start"] >= opening] or segments
    prompt = (f"Recording: {info['title']}\nLength: {clock(segments[-1]['end'])}\n\n"
              f"Transcript (each line starts with its time):\n{transcript_text(message)}")
    raw = writer.write(system, prompt, extras_schema(want))
    try:
        answer = json.loads(raw[raw.find("{"): raw.rfind("}") + 1])
    except ValueError as e:
        raise AIError("The AI didn't answer in the expected format") from e
    quotes, reminder, notes = check_extras(answer, segments, opening, voice.get("avoid_words") or [], when)
    for q in quotes if "quotes" in want else []:
        first = " ".join(q["quote"].split()[:7])
        d = client.post("/api/addon/drafts", json={
            "title": f"Quote: {first}{'…' if len(q['quote'].split()) > 7 else ''}"[:300], "body": q["caption"] or q["quote"],
            "data": {"ai": {**base, "part": "quote", "quote": q["quote"], "start": q["start"], "notes": notes}},
        }).raise_for_status().json()
        made.append(d["content_id"])
    if reminder and "reminder" in want:
        d = client.post("/api/addon/drafts", json={
            "title": f"Reminder: {nxt.get('name') or 'next service'}"[:300], "body": reminder["text"],
            "data": {"ai": {**base, "part": "reminder", "hook": reminder["hook"], "next_service": nxt or None, "notes": notes}},
        }).raise_for_status().json()
        made.append(d["content_id"])
    return {"quotes": len(quotes) if "quotes" in want else None, "reminder": bool(reminder) if "reminder" in want else None, "notes": len(notes)}


def _get_transcript(client: httpx.Client, media_id: int, payload: dict) -> dict:
    doc_id = payload.get("transcript_media_id")
    if not doc_id:
        kids = client.get(f"/api/addon/media/{media_id}/derived").raise_for_status().json()
        doc_id = next((k["id"] for k in reversed(kids) if k["filename"] == "transcript.json"), None)
    if not doc_id:
        raise AIError("This recording has no transcript yet. Transcribe it first.", retry=False)
    return client.get(f"/api/addon/media/{doc_id}/file").raise_for_status().json()


def payload_of(job: dict) -> dict:
    return job.get("payload") or {}


def handle(client: httpx.Client, job: dict, writer: Writer, org_name: str,
           say: Callable[[str, float], None] = lambda stage, progress: None) -> dict:
    """Writes the drafts asked for. `say` tells core what it is doing now, so the app can show it."""
    media_id = job["subject"]["media_id"]
    say("Reading the transcript", 0.05)
    info = client.get(f"/api/addon/media/{media_id}").raise_for_status().json()
    doc = _get_transcript(client, media_id, job.get("payload") or {})
    segments = [s for s in doc.get("segments", []) if s.get("text")]
    limits = doc.get("limits")
    if not segments:
        raise AIError("The transcript has no speech in it, so there is nothing to draft from", retry=False)
    text = transcript_text(segments)
    if len(text) > MAX_TRANSCRIPT_CHARS:
        raise AIError("This transcript is too long to draft from in one go", retry=False)
    voice = client.get("/api/addon/brand").raise_for_status().json()
    prompt = (f"Recording: {info['title']}\nLength: {clock(segments[-1]['end'])}\n\n"
              f"Transcript (each line starts with its time):\n{text}")
    system = SYSTEM.format(org=org_name or "the organization")
    if voice.get("structure"):
        system += f"\n\nService structure: {voice['structure']} Clips and the description come from the message only."
    if voice.get("block"):
        system += f"\n\n{voice['block']}"
    parts = [p for p in (payload_of(job).get("parts") or PARTS) if p in PARTS]  # only what was asked for is written
    made: list[int] = []
    base = {"recording_id": media_id, "job_id": job["id"], "model": writer.name, "brand_rev": voice.get("rev")}
    result: dict[str, Any] = {"content_ids": made, "parts": parts, "clips": 0, "notes": 0, "model": writer.name, "brand_rev": voice.get("rev")}
    if "video" in parts or "clips" in parts:
        say("Writing the " + " and ".join(w for p, w in (("video", "video title"), ("clips", "clip captions")) if p in parts), 0.15)
        raw = writer.write(system, prompt)
        try:
            answer = json.loads(raw[raw.find("{"): raw.rfind("}") + 1])
        except ValueError as e:
            raise AIError("The AI didn't answer in the expected format") from e
        titles, description, clips, notes = check(answer, segments, voice.get("opening_s") or 0, voice.get("avoid_words") or [])
        if limits:
            # A proposed clip may bridge a missing section even if its quoted sentence is present.
            allowed = [c for c in clips if c["start"] >= limits["start"] and
                       (limits["end"] is None or c["end"] <= limits["end"]) and
                       not any(c["start"] < b and c["end"] > a for a, b in limits["hidden"])]
            if len(allowed) != len(clips):
                notes.append("Some clip suggestions crossed a cut or hidden section and were left out.")
            clips = allowed
        result["notes"] = len(notes)
        if "video" in parts:
            video = client.post("/api/addon/drafts", json={
                "title": titles[0], "body": description, "media_id": None if limits else media_id,
                "data": {"ai": {**base, "part": "video", "title_options": titles[1:], "notes": notes}},
            }).raise_for_status().json()
            made.append(video["content_id"])
        if "clips" in parts:
            for i, c in enumerate(clips, 1):
                d = client.post("/api/addon/drafts", json={
                    "title": f"Clip {i}: {info['title']}"[:300], "body": c["caption"],
                    "data": {"ai": {**base, "part": "clip", "start": c["start"], "end": c["end"], "quote": c["quote"]}},
                }).raise_for_status().json()
                made.append(d["content_id"])
            result["clips"] = len(clips)
    if "quotes" in parts or "reminder" in parts:
        say("Writing the " + " and ".join(w for p, w in (("quotes", "quote posts"), ("reminder", "reminder")) if p in parts), 0.4)
        extra = write_extras(client, job, writer, org_name, info, segments, voice, base, parts, made)
        result["quotes"], result["reminder"] = extra["quotes"], extra["reminder"]
        result["notes"] = result["notes"] + extra["notes"]
    if "post" in parts:
        say("Writing the study notes", 0.55 if len(parts) > 1 else 0.15)
    result["article"] = write_article(client, job, writer, org_name, info, segments, voice, base, made) if "post" in parts else "not asked for"
    say("Saving the drafts", 0.97)
    return result


def write_article(client: httpx.Client, job: dict, writer: Writer, org_name: str, info: dict, segments: list[dict],
                  voice: dict, base: dict, made: list[int]) -> str:
    """The short website post, to docs/SERMON-ARTICLE-STANDARD.md. It is a draft like the rest. If it can't be written the
    other drafts stand, and the reason goes in the job's result instead of failing the job."""
    payload = job.get("payload") or {}
    opening = voice.get("opening_s") or 0
    held = article.hold_reason(segments, opening)
    if held:
        return f"held: {held}"
    message = [s for s in segments if s["start"] >= opening]
    system = article.SYSTEM.format(org=org_name or "the organization")
    if voice.get("structure"):
        system += (f"\n\nService structure: {voice['structure']} Write the article from the message only; "
                   "leave a closing call described here out of the takeaways, the verse and the challenge.")
    if voice.get("block"):
        system += f"\n\n{voice['block']}"
    prompt = (f"Recording: {info['title']}\nLength: {clock(segments[-1]['end'])}\n\n"
              f"Transcript (each line starts with its time):\n{transcript_text(message)}")
    best = best_answer = None
    rounds = 0
    try:
        for rounds in range(article.REVISIONS + 1):  # the first answer, then up to REVISIONS rewrites against the checks
            ask = prompt if best is None else article.revise_prompt(prompt, best_answer, best["issues"])
            raw = writer.write(system, ask, article.SCHEMA)
            answer = json.loads(raw[raw.find("{"): raw.rfind("}") + 1])
            built = article.build(answer, segments, opening_s=opening, avoid=voice.get("avoid_words") or [],
                                  service_date=str(payload.get("service_date") or ""), default_speaker=voice.get("speaker") or "")
            if best is None or len(built["issues"]) <= len(best["issues"]):
                best, best_answer = built, answer
            if not best["issues"]:
                break
    except (AIError, ValueError, KeyError, TypeError) as e:
        if best is None:
            return f"not written: {e}"  # a failed rewrite keeps the best earlier answer
    built = best
    built["meta"]["revisions"] = rounds
    d = client.post("/api/addon/drafts", json={
        "title": built["title"], "body": built["body"], "media_id": None,
        "data": {"ai": {**base, "part": "article", "article": built["meta"], "checklist": built["checklist"],
                        "flags": built["flags"], "notes": built["notes"]}},
    }).raise_for_status().json()
    made.append(d["content_id"])
    return "written"


class _Beat:
    """Keeps the lease alive while the AI thinks, which can take minutes on a long service."""

    def __init__(self, client: httpx.Client, job_id: int, every: float = 30) -> None:
        self.stop = threading.Event()
        self.client, self.job_id, self.now = client, job_id, {}
        self.t = threading.Thread(target=self._run, args=(every,), daemon=True)

    def _send(self) -> None:
        try:
            self.client.post(f"/api/addon/jobs/{self.job_id}/heartbeat", json={**self.now, "worker": WORKER})
        except httpx.HTTPError:
            pass

    def say(self, stage: str, progress: float) -> None:
        """What it is doing now, sent at once (and again with every beat)."""
        self.now = {"stage": stage, "progress": progress}
        self._send()

    def _run(self, every: float) -> None:
        while not self.stop.wait(every):
            self._send()

    def __enter__(self) -> _Beat:
        self.t.start()
        return self

    def __exit__(self, *_: object) -> None:
        self.stop.set()


def work_once(client: httpx.Client, writer_for: Callable[[dict], Writer] = make_writer) -> bool:
    """Takes at most one job, and only once a person has set up the AI. Returns whether there was one."""
    conf = client.get("/api/addon/settings").raise_for_status().json()
    if not ready(conf.get("settings") or {}):
        return False  # jobs wait in the queue until the AI key is set
    job = client.post("/api/addon/jobs/lease", json={"kinds": [KIND]}).raise_for_status().json()["job"]
    if not job:
        return False
    try:
        with _Beat(client, job["id"]) as beat:
            result = handle(client, job, writer_for(conf["settings"]), conf.get("org", {}).get("name", ""), beat.say)
    except AIError as e:
        client.post(f"/api/addon/jobs/{job['id']}/fail", json={"error": str(e), "retry": e.retry})
    except Exception as e:  # noqa: BLE001  report it; core decides whether to retry
        client.post(f"/api/addon/jobs/{job['id']}/fail", json={"error": f"{type(e).__name__}: {e}"[:300]})
    else:
        client.post(f"/api/addon/jobs/{job['id']}/complete", json={"result": result}).raise_for_status()
    return True


def current_token() -> str:
    """The key from the environment, or else from the file core writes when a person turns this add-on on."""
    if os.environ.get("URPOST_ADDON_TOKEN"):
        return os.environ["URPOST_ADDON_TOKEN"]
    try:
        return Path(os.environ.get("URPOST_ADDON_TOKEN_FILE", "/key/token")).read_text().strip()
    except OSError:
        return ""


def main() -> None:
    client, token = None, ""
    while True:
        latest = current_token()
        if not latest:  # not turned on yet (or turned off): wait quietly
            time.sleep(10)
            continue
        if client is None or latest != token:
            token = latest
            client = httpx.Client(base_url=os.environ.get("URPOST_URL", "http://core:8200"), headers={"Authorization": f"Bearer {token}"}, timeout=60)
        try:
            busy = work_once(client)
        except httpx.HTTPError:
            busy = False  # core is restarting or unreachable, or the key was turned off; try again shortly
        if not busy:
            time.sleep(10)


if __name__ == "__main__":
    main()
