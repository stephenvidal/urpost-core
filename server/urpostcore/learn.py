"""Learning the voice from a person's edits (batch 3).

When a person changes a draft the AI wrote, urPost compares the AI's words with theirs and offers what it noticed as
plain suggestions: "You shortened this. Keep posts short?", "You took out the emoji", "You took out the hashtags",
"You removed "guys"", and always "Save your version as an example". Nothing is learned by itself: a person picks what
to keep, it goes into the brand voice **draft**, and an Admin approves that version like any other change. The
comparison is plain text rules, no AI call, so it costs nothing and says exactly why it suggests each thing.

A thumbs-down ("Doesn't sound like us") keeps the draft's words with the reasons a person ticked, so drafts are told
not to write like it. Also only in the draft, also approved by an Admin.
"""

from __future__ import annotations

import re
from typing import Any

from . import brand, versions
from .models import ContentItem, Organization, Revision, ServerState
from .scope import Scope

EMOJI = re.compile("[\U0001F300-\U0001FAFF☀-➿\U0001F1E6-\U0001F1FF]")
HASHTAG = re.compile(r"(?<!\w)#\w+")
WORD = re.compile(r"[A-Za-z][A-Za-z'’]{3,}")
# Common words never offered as "never use": dropping one is about the sentence, not the voice.
COMMON = set("""
about above after again against also because been before being below between both came come could does doing done down
during each even every first from have having here into just know like made make many more most much must never only other
over same should some such than that their them then there these they thing this those through today very want were what
when where which while will with would your yours ours just also week weeks sunday service church join live watch tonight
morning evening message word words people everyone friends family amen jesus christ lord god spirit holy faith pray prayer
""".split())
REASONS = {
    "formal": "too formal", "casual": "too casual", "long": "too long", "short": "too short", "hype": "too much hype",
    "words": "words we don't use", "facts": "says something that isn't true", "other": "",
}


def _key(org_id: int, content_id: int) -> str:
    return f"learn:{org_id}:{content_id}"


def pair(scope: Scope, content_id: int) -> tuple[ContentItem, Revision, Revision] | None:
    """The AI's draft and the person's latest words for one content item, when a person changed an AI draft."""
    c = scope.get(ContentItem, content_id)
    if c is None:
        return None
    revs = scope.all(Revision, Revision.content_id == c.id, order_by=Revision.rev)
    if not revs or revs[0].author_kind != "addon":
        return None
    last = revs[-1]
    if last.author_kind == "addon" or (last.body or "").strip() == (revs[0].body or "").strip():
        return None
    return c, revs[0], last


def _sentences(t: str) -> int:
    return len([s for s in re.split(r"(?<=[.!?])\s+", t.strip()) if s.strip()])


def suggestions(scope: Scope, content_id: int) -> list[dict[str, Any]]:
    """What the edit suggests, as {id, label, detail}. Empty when there is nothing to learn from."""
    p = pair(scope, content_id)
    if p is None:
        return []
    _, ai, mine = p
    before, after = (ai.body or "").strip(), (mine.body or "").strip()
    out: list[dict[str, Any]] = []
    if before and len(after) < len(before) * 0.8:
        short = _sentences(after) <= 2
        out.append({"id": "shorter", "label": "Keep posts short" if short else "Keep posts shorter",
                    "detail": f"You cut it from {len(before)} to {len(after)} characters."})
    elif before and len(after) > len(before) * 1.25:
        out.append({"id": "longer", "label": "Say a little more", "detail": f"You grew it from {len(before)} to {len(after)} characters."})
    if EMOJI.search(before) and not EMOJI.search(after):
        out.append({"id": "no_emoji", "label": "Leave out emoji", "detail": "You took the emoji out."})
    if HASHTAG.search(before) and not HASHTAG.search(after):
        out.append({"id": "no_hashtags", "label": "Leave out hashtags", "detail": "You took the hashtags out."})
    if before.count("!") >= 2 and after.count("!") == 0:
        out.append({"id": "calmer", "label": "Calmer, without exclamation marks", "detail": "You took out every exclamation mark."})
    low = after.lower()
    gone: list[str] = []
    for w in WORD.findall(before):
        lw = w.lower().strip("'’")
        if lw in COMMON or lw in {g.lower() for g in gone} or re.search(rf"\b{re.escape(lw)}\b", low):
            continue
        gone.append(w)
    for w in gone[:2]:
        out.append({"id": f"avoid:{w.lower()}", "label": f"Never use “{w}”", "detail": "You removed it from the draft."})
    out.append({"id": "example", "label": "Save your version as an example", "detail": "Drafts learn the voice from a few good examples."})
    return out


def is_done(scope: Scope, content_id: int) -> bool:
    row = scope.db.get(ServerState, _key(scope.org_id, content_id))
    p = pair(scope, content_id)
    return bool(row and p and (row.value or {}).get("rev", 0) >= p[2].rev)


def mark_done(scope: Scope, content_id: int, how: str) -> None:
    p = pair(scope, content_id)
    rev = p[2].rev if p else 0
    key = _key(scope.org_id, content_id)
    row = scope.db.get(ServerState, key)
    value = {"rev": rev, "how": how}
    if row is None:
        scope.db.add(ServerState(key=key, value=value))
    else:
        row.value = value


def _draft(scope: Scope, user_id: int):  # noqa: ANN202
    v = versions.draft(scope, brand.SCOPE)
    if v is None:
        data = None
        if versions.current(scope, brand.SCOPE) is None:  # nothing yet: start from the organization's name
            org = scope.db.get(Organization, scope.org_id)
            data = brand.starter(org.name if org else "").model_dump()
        v = versions.start_draft(scope, brand.SCOPE, user_id, data)
    return v


def apply(scope: Scope, content_id: int, ids: list[str], user_id: int, platform: str = "") -> list[str]:
    """Puts the chosen suggestions into the brand voice draft. Returns what changed, in words."""
    offered = {s["id"]: s for s in suggestions(scope, content_id)}
    chosen = [i for i in ids if i in offered]
    if not chosen:
        return []
    _, _, mine = pair(scope, content_id)  # type: ignore[misc]
    v = _draft(scope, user_id)
    d = brand.clean(v.data)
    done: list[str] = []
    for i in chosen:
        if i == "shorter":
            d.tone.detail = max(0, d.tone.detail - 1)
            rule = "Keep posts short: one or two sentences" if offered[i]["label"] == "Keep posts short" else "Keep posts shorter than a first draft tends to be"
            if rule not in d.learned:
                d.learned.append(rule)
            done.append("shorter posts")
        elif i == "longer":
            d.tone.detail = min(4, d.tone.detail + 1)
            done.append("a little more detail")
        elif i == "no_emoji":
            d.emoji = "none"
            done.append("no emoji")
        elif i == "no_hashtags":
            d.hashtags.policy = "none"
            done.append("no hashtags")
        elif i == "calmer":
            d.tone.energy = max(0, d.tone.energy - 1)
            if "No exclamation marks" not in d.learned:
                d.learned.append("No exclamation marks")
            done.append("a calmer tone")
        elif i.startswith("avoid:"):
            word = offered[i]["label"][len("Never use “"):-1]
            if word.lower() not in {w.lower() for w in d.avoid_words}:
                d.avoid_words.append(word)
            done.append(f"never “{word}”")
        elif i == "example":
            text = (mine.body or "").strip()[:600]
            if text and not any(e.text.strip() == text for e in d.examples):
                d.examples = [*d.examples, brand.Example(platform=platform, text=text)][-4:]
            done.append("your version as an example")
    d.learned = d.learned[-brand.MAX_LEARNED:]
    versions.edit_draft(v, brand.clean(d.model_dump()).model_dump(), None)
    mark_done(scope, content_id, "learned")
    return done


def not_like_us(scope: Scope, content_id: int, reasons: list[str], note: str, user_id: int, platform: str = "") -> int:
    """Keeps this draft's words as "doesn't sound like us", with why, in the brand voice draft. Returns the draft rev."""
    c = scope.get(ContentItem, content_id)
    revs = scope.all(Revision, Revision.content_id == content_id, order_by=Revision.rev) if c else []
    if not revs or revs[0].author_kind != "addon":
        raise LookupError("Only a draft urPost wrote can be marked as not sounding like us")
    text = (revs[-1].body or "").strip()[:600]
    why = ", ".join([REASONS[r] for r in reasons if REASONS.get(r)] + ([note.strip()[:120]] if note.strip() else []))
    v = _draft(scope, user_id)
    d = brand.clean(v.data)
    d.not_like_us = [m for m in d.not_like_us if m.text.strip() != text] + [brand.Miss(platform=platform, text=text, why=why)]
    versions.edit_draft(v, brand.clean(d.model_dump()).model_dump(), None)
    return v.rev
