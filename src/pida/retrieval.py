"""BM25 retrieval with the caller's role filter applied before ranking.

Each role gets its own index built only from the chunks it may see, so a
restricted chunk is never scored, ranked or returned for a role outside its
allowed_roles; even term statistics (IDF) come from visible chunks only.
Databricks Vector Search replaces this in the designed (not deployed) M4.

Two query-side rules, both narrowing only:
- A query that names segments ("SEG-04") is limited to chunks covering one of
  them, unless the caller passes an explicit segment filter.
- At most `per_doc` chunks per document, so a question that needs a report
  and a contract gets both instead of five chunks of the same report.
"""

import math
import re
from collections import Counter

_SEGMENT = re.compile(r"\bSEG-\d{2}\b", re.IGNORECASE)
_TOKEN = re.compile(r"[a-z0-9]+(?:[-.][a-z0-9]+)*")
STOPWORDS = frozenset(
    "a an and are as at be by did do does for from had has have how in is it its of on or "
    "the their this to was were what when where which who why will with".split())


_SUFFIXES = ("ations", "ation", "ments", "ment", "ings", "ing", "ions", "ion", "ies", "ied", "es", "ed",
             "ly", "s", "e")


def stem(word):
    """A crude suffix stripper (expires, expire -> expir; inspection,
    inspected -> inspect). Words with digits (SEG-04, 2026-10-13) are kept."""
    if any(ch.isdigit() for ch in word):
        return word
    for _ in range(2):
        for suf in _SUFFIXES:
            if word.endswith(suf) and len(word) - len(suf) >= 4:
                word = word[: -len(suf)]
                break
    return word


def tokenize(text):
    toks = []
    for t in _TOKEN.findall(text.lower()):
        t = t.rstrip(".")
        if t and t not in STOPWORDS:
            toks.append(stem(t))
    return toks


class _Bm25:
    def __init__(self, chunks, k1=1.5, b=0.75):
        self.chunks = list(chunks)
        self.k1, self.b = k1, b
        self.tfs = [Counter(tokenize(c.text)) for c in self.chunks]
        self.lens = [sum(tf.values()) for tf in self.tfs]
        self.avg = (sum(self.lens) / len(self.lens)) if self.lens else 0.0
        df = Counter(t for tf in self.tfs for t in tf)
        n = len(self.chunks)
        self.idf = {t: math.log(1 + (n - d + 0.5) / (d + 0.5)) for t, d in df.items()}

    def scores(self, query_tokens):
        out = []
        for tf, length in zip(self.tfs, self.lens):
            s = 0.0
            for t in query_tokens:
                f = tf.get(t)
                if f:
                    s += self.idf[t] * f * (self.k1 + 1) / (f + self.k1 * (1 - self.b + self.b * length / self.avg))
            out.append(s)
        return out


class Index:
    def __init__(self, chunks):
        self.chunks = list(chunks)
        roles = sorted({r for c in self.chunks for r in c.allowed_roles})
        self._by_role = {r: _Bm25([c for c in self.chunks if c.visible_to(r)]) for r in roles}

    def search(self, query, role, k=5, segment=None, doc_type=None, per_doc=2):
        """Top-k hits [{chunk, score}] among chunks `role` may see. An unknown
        role sees nothing. Filters narrow the visible set; they never widen it."""
        bm = self._by_role.get(role)
        if bm is None:
            return []
        named = {segment} if segment else {s.upper() for s in _SEGMENT.findall(query)}
        scored = []
        for chunk, score in zip(bm.chunks, bm.scores(tokenize(query))):
            if score <= 0:
                continue
            if named and not named & set(chunk.segments):
                continue
            if doc_type and chunk.doc_type != doc_type:
                continue
            scored.append((score, chunk))
        scored.sort(key=lambda x: (-x[0], x[1].chunk_id))
        hits, per = [], {}
        for s, c in scored:
            if per.get(c.doc_id, 0) >= per_doc:
                continue
            per[c.doc_id] = per.get(c.doc_id, 0) + 1
            hits.append({"chunk": c, "score": round(s, 4)})
            if len(hits) == k:
                break
        return hits
