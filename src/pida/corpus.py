"""Build the local corpus: generate -> PDF -> parse -> chunk -> extract -> index."""

import json
import tempfile
from dataclasses import dataclass
from pathlib import Path

from . import chunking, extract, generator, parse, retrieval


@dataclass
class Corpus:
    doc_dir: Path
    registry: list
    texts: dict
    chunks: list
    index: retrieval.Index
    findings: list
    quarantine: list
    ground_truth: dict

    def chunk_roles(self):
        return {c.chunk_id: c.allowed_roles for c in self.chunks}

    def severity_by_segment(self):
        return {f["segment"]: f["severity"] for f in self.findings}


def build(doc_dir=None, seed=generator.DEFAULT_SEED):
    d = Path(doc_dir) if doc_dir else Path(tempfile.mkdtemp(prefix="pida-docs-"))
    generator.write(d, seed=seed)
    registry, texts = parse.load_corpus(d)
    chunks = chunking.chunk_corpus(registry, texts)
    findings, quarantine = extract.extract_findings(registry, texts)
    gt = json.loads((d / "ground_truth.json").read_text())["documents"]
    return Corpus(d, registry, texts, chunks, retrieval.Index(chunks), findings, quarantine, gt)
