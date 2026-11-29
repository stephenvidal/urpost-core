"""Find Bible verses that are quoted WITHOUT being named ("God did not give us the spirit of ... and of a sound mind").
Deterministic: normalised word trigrams of each transcript segment are looked up in an index of every KJV verse; a verse is
accepted when enough trigrams match. Preachers paraphrase, so this is deliberately a little loose, and the shown text is
always the real verse with its reference, never the speaker's words."""
from __future__ import annotations
import re
from collections import defaultdict
from scripture import BOOKS

SYN = {"given": "give", "gave": "give", "hath": "has", "doth": "does", "unto": "to", "thy": "your", "thee": "you", "ye": "you", "shalt": "shall"}
norm = lambda t: [SYN.get(w, w) for w in re.findall(r"[a-z']+", t.lower())]


class QuoteIndex:
    def __init__(self, bible):
        self.b, self.idx, self.size = bible, defaultdict(set), {}
        for book in BOOKS:
            for ci, ch in enumerate(bible.books[book], 1):
                for vi, v in enumerate(ch, 1):
                    w = norm(re.sub(r"[{}]", "", v)); key = (book, ci, vi)
                    tri = {tuple(w[i:i + 3]) for i in range(len(w) - 2)}; self.size[key] = max(1, len(tri))
                    for t in tri: self.idx[t].add(key)

    def match(self, text: str, min_shared=4, min_frac=0.3):
        w = norm(text); tri = {tuple(w[i:i + 3]) for i in range(len(w) - 2)}
        if len(tri) < 4: return None
        hits = defaultdict(int)
        for t in tri:
            ks = self.idx.get(t, ())
            if len(ks) > 40: continue          # a trigram found in dozens of verses ("and the lord") says nothing
            for k in ks: hits[k] += 1
        best = None
        for k, n in hits.items():
            frac = max(n / self.size[k], n / len(tri))
            if n >= min_shared and frac >= min_frac and (best is None or n > best[1]): best = (k, n, frac)
        return best
