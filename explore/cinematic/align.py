"""Put real times on a person's corrected transcript: the WORDS come from the person (or the add-on's text after
misheard fixes), the TIMES come from Whisper's word timings on the actual audio. Deterministic (difflib on normalised
words); a word Whisper misheard ("Same" for "Satan") takes its time from its neighbours."""
from __future__ import annotations
import difflib, json, re, sys
from pathlib import Path

norm = lambda w: re.sub(r"[^a-z0-9']", "", w.lower())


def align(text_doc: dict, timed_doc: dict) -> dict:
    tw = [w for s in timed_doc["segments"] for w in s.get("words", [])]
    rows = [(si, w) for si, s in enumerate(text_doc["segments"]) for w in s["text"].split()]
    a, b = [norm(w) for _, w in rows], [norm(w["w"]) for w in tw]
    times: list = [None] * len(rows)
    for op, a0, a1, b0, b1 in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        if op == "equal":
            for k in range(a1 - a0): times[a0 + k] = (tw[b0 + k]["start"], tw[b0 + k]["end"])
        elif op == "replace":   # misheard words: the person's words take the span of what Whisper heard in their place
            lo, hi = tw[b0]["start"], tw[b1 - 1]["end"]; n = sum(len(rows[k][1]) + 1 for k in range(a0, a1)); acc = 0
            for k in range(a0, a1):
                L = len(rows[k][1]) + 1; times[k] = (lo + (hi - lo) * acc / n, lo + (hi - lo) * (acc + L) / n); acc += L
    matched = sum(t is not None for t in times)
    # fill unmatched words between their matched neighbours, by letters
    i = 0
    while i < len(times):
        if times[i] is None:
            j = i
            while j < len(times) and times[j] is None: j += 1
            lo = times[i - 1][1] if i > 0 else (times[j][0] - 0.4 * (j - i) if j < len(times) else 0.0)
            hi = times[j][0] if j < len(times) else lo + 0.4 * (j - i)
            need = 0.32 * (j - i)        # a run with a long gap around it sits next to the speech it belongs to, not across the pause
            if hi - lo > need + 0.6:
                first_of_seg = i == 0 or rows[i - 1][0] != rows[i][0]
                if first_of_seg: lo = hi - need
                else: hi = lo + need
            n = sum(len(rows[k][1]) + 1 for k in range(i, j)); acc = 0
            for k in range(i, j):
                L = len(rows[k][1]) + 1; times[k] = (lo + (hi - lo) * acc / n, lo + (hi - lo) * (acc + L) / n); acc += L
            i = j
        else: i += 1
    out = {"language": text_doc.get("language", "en"), "segments": [], "aligned": {"words": len(rows), "matched": matched}}
    for si, s in enumerate(text_doc["segments"]):
        ws = [{"w": w, "start": round(times[k][0], 2), "end": round(times[k][1], 2)} for k, (sj, w) in enumerate(rows) if sj == si]
        if ws: out["segments"].append({"start": ws[0]["start"], "end": ws[-1]["end"], "text": s["text"], "words": ws})
    return out


if __name__ == "__main__":
    r = align(json.loads(Path(sys.argv[1]).read_text()), json.loads(Path(sys.argv[2]).read_text()))
    Path(sys.argv[3]).write_text(json.dumps(r, indent=1)); print(r["aligned"])
    for s in r["segments"]: print(s["start"], s["end"], s["text"])
