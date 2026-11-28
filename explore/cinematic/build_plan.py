"""transcript.json -> plan.json: scripture moments from the transcript plus the title, speaker and topic tags a person (or the
AI drafts add-on) supplies. This is the whole interface between the transcript and the renderer."""
import json, sys, re
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
from bible import Bible
import scripture

def build(transcript, bible_path, meta):
    doc = json.loads(Path(transcript).read_text()); b = Bible(bible_path)
    ms = scripture.find(doc, b)
    scs = [dict(ref=m.ref, t=round(m.t, 2), hold=round(m.hold, 2),
                text=re.sub(r"\s+", " ", re.sub(r"[{}\[\]¶]", "", " ".join(b.verse(m.book, m.chapter, v) for v in range(m.v1, m.v2 + 1)))).strip(),
                spoken=m.spoken) for m in ms]
    return dict(duration=doc["segments"][-1]["end"] + 2.0, scriptures=scs, **meta)

if __name__ == "__main__":
    meta = json.loads(sys.argv[3]); print(json.dumps(build(sys.argv[1], sys.argv[2], meta), indent=1))
