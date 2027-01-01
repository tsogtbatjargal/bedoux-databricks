"""Section-aware chunks with overlap and metadata (docs/contracts-pida.md).

Numbered headings ("2. Findings") start a section. A section longer than
max_chars is split on sentence boundaries, and the next chunk repeats the
last sentences of the previous one (up to overlap_chars) so a fact that
straddles a split is still found whole. Every chunk carries the registry's
metadata, including allowed_roles, so retrieval can filter before ranking.
Each chunk's text starts with a short context line (title, document id,
segments, section) so a section such as "Response times" still says which
contract and segments it belongs to.
"""

import re
from dataclasses import dataclass

HEADING = re.compile(r"^(\d+)\. ([A-Z][A-Za-z ,/-]{1,60})$")
_SENTENCE = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9])")


@dataclass(frozen=True)
class Chunk:
    chunk_id: str
    doc_id: str
    version: int
    doc_type: str
    segments: tuple
    allowed_roles: tuple
    section: str
    text: str

    def visible_to(self, role):
        return role in self.allowed_roles


def _sections(text):
    """[(heading, body)] with the document header as section "Header"."""
    current, body, out = "Header", [], []
    for raw in text.splitlines():
        line = raw.strip()
        if not line:
            continue
        m = HEADING.match(line)
        if m:
            out.append((current, " ".join(body)))
            current, body = m.group(2), []
        else:
            body.append(line)
    out.append((current, " ".join(body)))
    return [(h, re.sub(r"\s+", " ", b).strip()) for h, b in out if b.strip()]


def _split(body, max_chars, overlap_chars):
    sentences = _SENTENCE.split(body)
    pieces, cur = [], []
    for s in sentences:
        if cur and len(" ".join(cur + [s])) > max_chars:
            pieces.append(" ".join(cur))
            carry = []
            for prev in reversed(cur):
                if len(" ".join([prev] + carry)) > overlap_chars:
                    break
                carry.insert(0, prev)
            cur = carry
        cur.append(s)
    if cur:
        pieces.append(" ".join(cur))
    return pieces


def chunk_document(text, meta, max_chars=600, overlap_chars=150):
    """Chunks for one parsed document. `meta` is its registry row. The header
    block (title, ids, classification) is not its own chunk: every chunk already
    starts with that context, and a header chunk only took a retrieval slot."""
    if overlap_chars >= max_chars:
        raise ValueError("overlap must be smaller than the chunk size")
    chunks, n = [], 0
    for heading, body in _sections(text):
        if heading == "Header":
            continue
        for piece in _split(body, max_chars, overlap_chars):
            n += 1
            chunks.append(Chunk(
                chunk_id=f"{meta['doc_id']}:v{meta['version']}:c{n:02d}", doc_id=meta["doc_id"],
                version=int(meta["version"]), doc_type=meta["doc_type"],
                segments=tuple(meta["segments"]), allowed_roles=tuple(meta["allowed_roles"]),
                section=heading,
                text=f"[{meta['title']} | {meta['doc_id']} | {', '.join(meta['segments'])} | {heading}] {piece}"))
    return chunks


def chunk_corpus(registry, texts, **kw):
    out = []
    for row in registry:
        out.extend(chunk_document(texts[row["doc_id"]], row, **kw))
    return out
