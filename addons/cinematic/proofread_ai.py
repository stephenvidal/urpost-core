"""The transcript check (job kind `proofread`): the church's AI reads the transcript and lists the places that look
misheard (names, Bible books and references, church words), each with the exact words heard and what was most likely
said. It only suggests. Core keeps a suggestion only if those words really are in that line, adds the words the speech
tool itself was unsure of, and a person decides each one (server/urpostcore/proofread.py)."""

from __future__ import annotations

import json

SCHEMA = {
    "type": "object", "additionalProperties": False, "required": ["items"],
    "properties": {"items": {"type": "array", "items": {
        "type": "object", "additionalProperties": False, "required": ["line", "heard", "suggest", "kind", "why"],
        "properties": {"line": {"type": "integer"}, "heard": {"type": "string"}, "suggest": {"type": "string"},
                       "kind": {"type": "string", "enum": ["name", "scripture", "word", "unclear"]}, "why": {"type": "string"}}}}},
}
SYSTEM = ("You proofread speech-to-text transcripts of church teaching for the church's media team. You point out only "
          "words the speech tool most likely heard wrong. You answer only with JSON to the given schema.")
CHUNK_WORDS = 5000  # about 35 minutes of speech per request
PER_CHUNK = 25
UNSURE = 0.45


def _line(n: int, seg: dict) -> str:
    doubt = [w["word"] for w in seg.get("words") or [] if w.get("p") is not None and w["p"] < UNSURE]
    return f"[{n}] {seg.get('text', '').strip()}" + (f"   (speech tool unsure of: {', '.join(doubt[:6])})" if doubt else "")


def chunks(doc: dict) -> list[list[tuple[int, dict]]]:
    out, cur, words = [], [], 0
    for n, seg in enumerate(doc.get("segments") or []):
        if not (seg.get("text") or "").strip():
            continue
        cur.append((n, seg))
        words += len(seg["text"].split())
        if words >= CHUNK_WORDS:
            out.append(cur)
            cur, words = [], 0
    if cur:
        out.append(cur)
    return out


def prompt_for(part: list[tuple[int, dict]], context: dict, dictionary: dict) -> str:
    who = ", ".join(x for x in (context.get("title"), context.get("speaker"), context.get("org")) if x)
    names = dictionary.get("names") or []
    fixes = dictionary.get("fixes") or {}
    return "\n".join([
        f"This is part of the transcript of a church teaching{f' ({who})' if who else ''}. Each line starts with its number.",
        "List the places where the speech tool most likely heard a word wrong: names of people, churches, ministries and places;",
        "books of the Bible, chapter and verse numbers; Hebrew, Greek and church words; any word that makes no sense where it is.",
        "For each place give: the line number; `heard`, the words exactly as they are written in that line (copy them, one to",
        "six words); `suggest`, what was most likely said (leave it empty when you can't tell, so a person listens again);",
        "`kind`: name, scripture, word or unclear; `why`, a few words.",
        "Do not correct grammar, filler words, repeated words or the speaker's style. Do not rewrite sentences.",
        f"Give at most {PER_CHUNK} places, the most likely mistakes first. If nothing looks misheard, give an empty list.",
        *([f"Names this church uses (spelled right): {', '.join(names)}."] if names else []),
        *([f"Already corrected by the church's dictionary: {'; '.join(f'{h} → {c}' for h, c in list(fixes.items())[:30])}."] if fixes else []),
        "",
        *(_line(n, seg) for n, seg in part),
    ])


def check(writer, doc: dict, context: dict, dictionary: dict, on_part=None) -> dict:  # noqa: ANN001
    """Asks the AI part by part. Returns {items, model, parts}; items keep the transcript's own line numbers."""
    items, parts = [], chunks(doc)
    for k, part in enumerate(parts, 1):
        if on_part:
            on_part(k, len(parts))
        text = writer.write(SYSTEM, prompt_for(part, context, dictionary), SCHEMA)
        try:
            got = json.loads(text)
        except ValueError:
            continue  # one unreadable answer loses that part's suggestions, never the check
        lines = {n for n, _ in part}
        items += [x for x in (got.get("items") if isinstance(got, dict) else None) or [] if isinstance(x, dict) and x.get("line") in lines][:PER_CHUNK]
    return {"items": items, "model": getattr(writer, "name", ""), "parts": len(parts)}
