"""transcript.json -> plan.json: scripture moments from the transcript plus the title, speaker and topic tags a person (or the
AI drafts add-on) supplies. This is the whole interface between the transcript and the renderer."""
import json, sys, re
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
from bible import Bible
import scripture

PHRASE_MAX, PHRASE_MIN = 9, 2


def clean(doc, misheard):
    """Transcript fixes from the brand voice (Trabaphire -> Tribe of Fire), applied to a copy."""
    out = json.loads(json.dumps(doc))
    for seg in out["segments"]:
        for bad, good in (misheard or {}).items(): seg["text"] = re.sub(bad, good, seg["text"], flags=re.I)
    return out


def phrases(doc, taken):
    """Short, punchy lines the speaker lands ("Satan attacks our identity.") become a centred title card for as long as they last.
    Chosen by rule: 2 to 9 words, a full stop or bang, not already a scripture."""
    out = []
    for seg in doc["segments"]:
        text = re.sub(r"\s+", " ", seg["text"]).strip(); n = len(text.split())
        if PHRASE_MIN <= n <= PHRASE_MAX and text[-1] in ".!?" and not any(abs(seg["start"] - t) < 1.0 for t in taken):
            out.append(dict(ref="", kind="phrase", t=round(seg["start"], 2), hold=round(max(2.6, seg["end"] - seg["start"] + 1.4), 2), text=text, spoken=""))
    return out


def build(transcript, bible_path, meta):
    doc = clean(json.loads(Path(transcript).read_text()), meta.get("misheard")); b = Bible(bible_path)
    ms = scripture.find(doc, b)
    scs = [dict(ref=m.ref, t=round(m.t, 2), hold=round(m.hold, 2),
                text=re.sub(r"\s+", " ", re.sub(r"[{}\[\]¶]", "", " ".join(b.verse(m.book, m.chapter, v) for v in range(m.v1, m.v2 + 1)))).strip(),
                spoken=m.spoken) for m in ms]
    if meta.get("quotes", True):
        import quotes
        qi = quotes.QuoteIndex(b)
        for seg in doc["segments"]:
            if any(abs(seg["start"] - s["t"]) < 3 for s in scs): continue
            m = qi.match(seg["text"])
            if m:
                (bk, ch, vs), n, fr = m; txt = b.verse(bk, ch, vs)
                scs.append(dict(ref=f"{bk} {ch}:{vs}", t=round(seg["start"], 2), hold=round(max(8.0, min(20.0, len(txt.split()) / 2.6 + 4)), 2), text=re.sub(r"[{}¶]", "", txt), spoken=seg["text"], kind="quote", match=round(fr, 2)))
        scs.sort(key=lambda s: s["t"])
    for a, b2 in zip(scs, scs[1:]): a["hold"] = round(max(2.5, min(a["hold"], b2["t"] - a["t"] - 0.6)), 2)
    ph = phrases(doc, [s["t"] for s in scs])
    allm = sorted(scs + ph, key=lambda s: s["t"])
    for a, b2 in zip(allm, allm[1:]): a["hold"] = round(max(2.2, min(a["hold"], b2["t"] - a["t"] - 0.4)), 2)
    # quiet captions for what is not on a card, so the screen is never just a background while someone teaches
    caps = []
    for seg in doc["segments"]:
        if any(m["t"] - 0.3 <= seg["start"] <= m["t"] + m["hold"] for m in allm): continue
        chunks = []
        for sent in re.findall(r"[^.!?]+[.!?]*", re.sub(r"\s+", " ", seg["text"]).strip()):
            ws = sent.split()
            if not ws: continue
            k = -(-len(ws) // 12); size = -(-len(ws) // k)      # a long sentence splits into even halves, not 12 + 2
            new = [ws[i:i + size] for i in range(0, len(ws), size)]
            if chunks and len(new[0]) < 3 and len(new) == 1: chunks[-1] += new[0]      # a lone "Faith!" rides with the line before it
            else: chunks += new
        tot = sum(len(c) for c in chunks); acc, dur = 0, max(2.0, seg["end"] - seg["start"])
        for c in chunks:
            caps.append(dict(t=round(seg["start"] + dur * acc / tot, 2), end=round(seg["start"] + dur * (acc + len(c)) / tot, 2), text=" ".join(c))); acc += len(c)
    return dict(captions=caps, duration=meta.get("duration") or doc["segments"][-1]["end"] + 2.0, scriptures=allm, **{k: v for k, v in meta.items() if k not in ("misheard", "duration")})

if __name__ == "__main__":
    meta = json.loads(sys.argv[3]); print(json.dumps(build(sys.argv[1], sys.argv[2], meta), indent=1))
