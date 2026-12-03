"""The brand voice: who we are and how we sound, written down once and given to every AI draft.

Ported from the hub. A person edits it (Add-ons › Brand voice) and an owner or admin approves it; drafts
use the approved version only (see ``versions.py``). It is style guidance and never overrides the drafting
rules: use only what the transcript says, never invent facts or scripture.

    approved(scope)                 -> (rev, BrandData) or None
    prompt_block(data, platforms)   the compact text that goes into system prompts (hard-capped)
"""

from __future__ import annotations

import re
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, field_validator

from . import versions
from .scope import Scope

SCOPE = "brand"
PLATFORMS = ("facebook", "instagram", "youtube")
PLATFORM_LABEL = {"facebook": "Facebook", "instagram": "Instagram", "youtube": "YouTube"}
BLOCK_LIMIT = 3500  # characters, about 900 tokens: small next to an hour-long transcript


def _cut(v: Any, n: int) -> str:
    return re.sub(r"\s+", " ", str(v or "")).strip()[:n]


def _items(v: Any, count: int, each: int) -> list[str]:
    if isinstance(v, str):
        v = [p for p in re.split(r"[\n;]", v)]
    out: list[str] = []
    for item in v or []:
        s = _cut(item, each)
        if s and s.lower() not in {o.lower() for o in out}:
            out.append(s)
    return out[:count]


class Speaker(BaseModel):
    model_config = ConfigDict(extra="ignore")
    name: str = ""
    title: str = ""  # e.g. Bishop
    refer_as: str = ""  # how a byline names them, e.g. "Bishop Marlon Curtis"
    usual: bool = False  # credited when a recording doesn't say who preached

    @field_validator("name", "title", "refer_as", mode="before")
    @classmethod
    def _s(cls, v: Any) -> str:
        return _cut(v, 120)

    def byline(self) -> str:
        return self.refer_as or " ".join(p for p in (self.title, self.name) if p)


class Hashtags(BaseModel):
    model_config = ConfigDict(extra="ignore")
    policy: Literal["none", "few", "always"] = "few"
    tags: list[str] = []

    @field_validator("tags", mode="before")
    @classmethod
    def _t(cls, v: Any) -> list[str]:
        return [t if t.startswith("#") else "#" + t for t in (s.replace(" ", "") for s in _items(v, 15, 40)) if len(t) > 1]


class Platforms(BaseModel):
    model_config = ConfigDict(extra="ignore")
    facebook: str = ""
    instagram: str = ""
    youtube: str = ""

    @field_validator("facebook", "instagram", "youtube", mode="before")
    @classmethod
    def _p(cls, v: Any) -> str:
        return _cut(v, 400)


class Example(BaseModel):
    model_config = ConfigDict(extra="ignore")
    platform: str = ""
    text: str = ""

    @field_validator("platform", mode="before")
    @classmethod
    def _pl(cls, v: Any) -> str:
        return _cut(v, 30)

    @field_validator("text", mode="before")
    @classmethod
    def _tx(cls, v: Any) -> str:
        return str(v or "").strip()[:600]


class Service(BaseModel):
    """How a recording is laid out, so drafts summarize the message and nothing else."""

    model_config = ConfigDict(extra="ignore")
    opening_min: float = 0  # the welcome before the message; left out of clips and key points
    closing: str = ""  # how the message usually ends, e.g. "a call to repentance with Acts 2:38"

    @field_validator("opening_min", mode="before")
    @classmethod
    def _o(cls, v: Any) -> float:
        try:
            return round(max(0.0, min(15.0, float(v))), 2)
        except (TypeError, ValueError):
            return 0.0

    @field_validator("closing", mode="before")
    @classmethod
    def _c(cls, v: Any) -> str:
        return _cut(v, 200)

    @property
    def configured(self) -> bool:
        return self.opening_min > 0 or bool(self.closing)


MAX_FIXES = 80  # transcript fixes grow as transcripts are checked (proofread.py)


class Fix(BaseModel):
    """A word the speech recognizer gets wrong, and what was really said."""

    model_config = ConfigDict(extra="ignore")
    heard: str = ""
    correct: str = ""

    @field_validator("heard", "correct", mode="before")
    @classmethod
    def _f(cls, v: Any) -> str:
        return _cut(v, 80)


class Tone(BaseModel):
    """Three sliders, 0 to 4, 2 being balanced (and left out of prompts): formal to casual, short to detailed,
    reverent to energetic."""

    model_config = ConfigDict(extra="ignore")
    casual: int = 2
    detail: int = 2
    energy: int = 2

    @field_validator("casual", "detail", "energy", mode="before")
    @classmethod
    def _step(cls, v: Any) -> int:
        try:
            return max(0, min(4, int(v)))
        except (TypeError, ValueError):
            return 2


TONE_WORDS = {
    "casual": {0: "very formal", 1: "fairly formal", 3: "fairly casual", 4: "very casual"},
    "detail": {0: "very short, one or two sentences", 1: "short", 3: "fairly detailed", 4: "detailed, with the full thought"},
    "energy": {0: "quiet and reverent", 1: "calm and reverent", 3: "fairly energetic", 4: "energetic and excited"},
}


def tone_line(t: Tone) -> str | None:
    words = [TONE_WORDS[k][getattr(t, k)] for k in ("casual", "detail", "energy") if getattr(t, k) != 2]
    return ("Tone: " + "; ".join(words) + ".") if words else None


class Miss(BaseModel):
    """A draft a person said does not sound like us, and why (thumbs-down). Drafts are told not to write like it."""

    model_config = ConfigDict(extra="ignore")
    platform: str = ""
    text: str = ""
    why: str = ""

    @field_validator("platform", mode="before")
    @classmethod
    def _pl(cls, v: Any) -> str:
        return _cut(v, 30)

    @field_validator("text", mode="before")
    @classmethod
    def _tx(cls, v: Any) -> str:
        return str(v or "").strip()[:600]

    @field_validator("why", mode="before")
    @classmethod
    def _why(cls, v: Any) -> str:
        return _cut(v, 200)


MAX_MISSES = 6
MAX_LEARNED = 10


class BrandData(BaseModel):
    """Everything is optional; empty fields are simply left out of prompts. Values are cleaned and
    capped rather than refused, so a long paste (or an AI suggestion) can't break the page."""

    model_config = ConfigDict(extra="ignore")
    name: str = ""
    also_known_as: list[str] = []
    tagline: str = ""
    mission: str = ""
    pillars: list[str] = []
    audience: str = ""
    speakers: list[Speaker] = []
    voice: list[str] = []
    do: list[str] = []
    dont: list[str] = []
    phrases: list[str] = []
    avoid_words: list[str] = []
    language: str = ""  # empty: write in the language of the recording
    scripture_rule: str = ""
    greeting: str = ""
    sign_off: str = ""
    emoji: Literal["none", "sparing", "free"] = "sparing"
    hashtags: Hashtags = Hashtags()
    platforms: Platforms = Platforms()
    examples: list[Example] = []
    service: Service = Service()
    misheard: list[Fix] = []
    tone: Tone = Tone()
    learned: list[str] = []  # rules taken from a person's edits of drafts (learn.py), approved like any other change
    not_like_us: list[Miss] = []  # drafts a person said don't sound like us (thumbs-down)

    @field_validator("name", "tagline", "language", mode="before")
    @classmethod
    def _short(cls, v: Any) -> str:
        return _cut(v, 160)

    @field_validator("mission", "audience", "scripture_rule", "greeting", "sign_off", mode="before")
    @classmethod
    def _long(cls, v: Any) -> str:
        return _cut(v, 400)

    @field_validator("also_known_as", mode="before")
    @classmethod
    def _aka(cls, v: Any) -> list[str]:
        return _items(v, 5, 80)

    @field_validator("pillars", mode="before")
    @classmethod
    def _pil(cls, v: Any) -> list[str]:
        return _items(v, 6, 80)

    @field_validator("voice", mode="before")
    @classmethod
    def _voi(cls, v: Any) -> list[str]:
        return _items(v, 8, 60)

    @field_validator("do", "dont", mode="before")
    @classmethod
    def _rules(cls, v: Any) -> list[str]:
        return _items(v, 10, 200)

    @field_validator("phrases", mode="before")
    @classmethod
    def _phr(cls, v: Any) -> list[str]:
        return _items(v, 12, 120)

    @field_validator("avoid_words", mode="before")
    @classmethod
    def _avo(cls, v: Any) -> list[str]:
        return _items(v, 30, 60)

    @field_validator("speakers", mode="before")
    @classmethod
    def _spk(cls, v: Any) -> list[Any]:
        return [s for s in (v or []) if isinstance(s, (dict, Speaker))][:8]

    @field_validator("misheard", mode="before")
    @classmethod
    def _mis(cls, v: Any) -> list[Any]:
        return [f for f in (v or []) if isinstance(f, (dict, Fix))][:MAX_FIXES]

    @field_validator("learned", mode="before")
    @classmethod
    def _lrn(cls, v: Any) -> list[str]:
        return _items(v, MAX_LEARNED, 200)

    @field_validator("not_like_us", mode="before")
    @classmethod
    def _miss(cls, v: Any) -> list[Any]:
        return [m for m in (v or []) if isinstance(m, (dict, Miss))][-MAX_MISSES:]

    @field_validator("examples", mode="before")
    @classmethod
    def _ex(cls, v: Any) -> list[Any]:
        return [e for e in (v or []) if isinstance(e, (dict, Example))][:4]

    def names(self) -> list[str]:
        return [n for n in [self.name, *self.also_known_as] if n]


def clean(data: dict[str, Any] | None) -> BrandData:
    return BrandData.model_validate(data or {})


def structure_text(data: BrandData) -> str:
    """The service layout in a sentence or two, for the drafting prompts. Empty when not set."""
    parts = []
    if data.service.opening_min:
        parts.append(f"Recordings open with about {data.service.opening_min:g} minutes of welcome before the message begins.")
    if data.service.closing:
        parts.append(f"The message usually ends with {data.service.closing}; that closing call to respond is not part of the message.")
    return " ".join(parts)


def starter(org_name: str) -> BrandData:
    """A first draft for a new brand voice: the organization's name and sensible defaults."""
    return BrandData(name=org_name, voice=["warm", "plain", "direct"],
                     do=["Speak to the reader as \"you\"; the church family is \"we\""],
                     dont=["Clickbait or hype", "Inventing facts, names or scripture"],
                     scripture_rule="Quote scripture only as it was read aloud, with the reference")


def approved(scope: Scope) -> tuple[int, BrandData] | None:
    v = versions.current(scope, SCOPE)
    return (v.rev, clean(v.data)) if v else None


# ---- Prompt text -------------------------------------------------------------------------------

EMOJI_RULE = {"none": "No emoji.", "sparing": "At most one emoji in a social post, none in blog posts or descriptions.",
              "free": "Emoji are welcome in social posts where they fit."}
HASHTAG_RULE = {"none": "No hashtags.", "few": "Social posts may end with 1 to 3 hashtags; a YouTube description at most 3, at the end.",
                "always": "Social posts end with 2 to 4 hashtags; a YouTube description at most 3, at the end."}


def prompt_block(data: BrandData, platforms: list[str] | None = None, limit: int = BLOCK_LIMIT, approved: bool = True) -> str:
    """The brand guide as compact text for a system prompt. Only filled-in fields appear. If it runs
    long, examples go first, then the words to avoid, then platform notes, so the core always fits.
    Without an approved brand (``approved=False``) only the name goes in, so drafts behave as they did
    before anyone set up a brand voice."""
    head: list[str] = []
    if data.name:
        head.append(f"Name: {data.name}" + (f" (also: {', '.join(data.also_known_as)}; spell these exactly)" if data.also_known_as else ""))
    for label, value in (("Tagline", data.tagline), ("Mission", data.mission), ("Audience", data.audience)):
        if value:
            head.append(f"{label}: {value}")
    if not approved:
        return _plain_block(data)
    if data.pillars:
        head.append("Pillars: " + " · ".join(data.pillars))
    if data.voice:
        head.append("Voice: " + ", ".join(data.voice))
    if data.do:
        head.append("Do: " + "; ".join(data.do))
    if data.learned:
        head.append("Learned from our own edits: " + "; ".join(data.learned))
    if data.dont:
        head.append("Don't: " + "; ".join(data.dont))
    if data.phrases:
        head.append("Phrases we use (only where they fit naturally): " + "; ".join(f'"{p}"' for p in data.phrases))
    if data.speakers:
        head.append("Our speakers: " + "; ".join(s.byline() or s.name for s in data.speakers if s.name or s.refer_as))
    if data.scripture_rule:
        head.append(f"Scripture: {data.scripture_rule}")
    tone = tone_line(data.tone)
    if tone:
        head.append(tone)
    if data.language:
        head.append(f"Write in {data.language}.")
    if data.greeting:
        head.append(f"Greeting we use: {data.greeting}")
    if data.sign_off:
        head.append(f"Sign-off we use: {data.sign_off}")
    head.append(EMOJI_RULE[data.emoji])
    tags = f" Our hashtags: {' '.join(data.hashtags.tags)}." if data.hashtags.tags and data.hashtags.policy != "none" else ""
    head.append(HASHTAG_RULE[data.hashtags.policy] + tags)
    line = _misheard_line(data)
    if line:
        head.append(line)

    plat = [f"On {PLATFORM_LABEL.get(p, p)}: {getattr(data.platforms, p)}" for p in (platforms or PLATFORMS) if getattr(data.platforms, p, "")]
    avoid = ["Never use these words or phrases: " + ", ".join(data.avoid_words)] if data.avoid_words else []
    examples = [f"Example of our voice ({e.platform or 'post'}): \"{e.text}\"" for e in data.examples if e.text]
    examples += [f"Not our voice, don't write like this{f' ({m.why})' if m.why else ''}: \"{m.text}\"" for m in data.not_like_us if m.text]
    tail = "This guide sets style only. It never overrides the rule to use only what the transcript says."

    def build(parts: list[str]) -> str:
        return "\n".join(["Our brand guide:", *(f"- {p}" for p in parts), tail])

    for parts in (head + plat + avoid + examples, head + plat + avoid, head + plat, head):
        text = build(parts)
        if len(text) <= limit:
            return text
    return build(head)[: limit - 3] + "..."


def sample_post(data: BrandData, platform: str = "facebook") -> str:
    """The shape a social post takes under these rules, with a placeholder for the words themselves. It shows what
    the rules do (greeting, sign-off, emoji, hashtags), without asking an AI to write anything."""
    lines = []
    if data.greeting:
        lines.append(data.greeting)
    lines.append("[the post's own words, " + (tone_line(data.tone) or "in a balanced tone").rstrip(".").lower() + "]")
    if data.emoji != "none":
        lines[-1] += " 🙏"
    if data.sign_off:
        lines.append(data.sign_off)
    if data.hashtags.policy != "none" and platform != "youtube":
        tags = data.hashtags.tags[: 3 if data.hashtags.policy == "few" else 4]
        if tags:
            lines.append(" ".join(tags))
    return "\n\n".join(lines)


def _misheard_line(data: BrandData) -> str | None:
    misheard = [f for f in data.misheard if f.heard and f.correct]
    if not misheard:
        return None
    return "The transcript may mishear these: " + "; ".join(f"{f.heard} → {f.correct}" for f in misheard[:20])


def _plain_block(data: BrandData) -> str:
    return f"About us:\n- Name: {data.name}" if data.name else ""
