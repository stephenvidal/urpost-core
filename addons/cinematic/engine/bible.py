"""Public-domain Bible text (King James Version, 1769). Loaded from a plain JSON file: [{name, chapters: [[verse, ...], ...]}]."""
import json
from pathlib import Path
from scripture import BOOKS


class Bible:
    def __init__(self, path):
        raw = json.loads(Path(path).read_text(encoding="utf-8-sig"))
        self.books = {BOOKS[i]: b["chapters"] for i, b in enumerate(raw)}   # same 66-book order

    def has(self, book, ch): return book in self.books and 1 <= ch <= len(self.books[book])
    def verse_count(self, book, ch): return len(self.books[book][ch - 1])
    def verse(self, book, ch, v):
        vs = self.books[book][ch - 1]
        return vs[v - 1].strip() if 1 <= v <= len(vs) else ""
