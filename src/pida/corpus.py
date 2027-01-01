"""Build the local corpus: generate -> PDF -> parse -> chunk -> extract -> index."""

import json
import tempfile
from dataclasses import dataclass
from pathlib import Path

from src.bedoux import boundaries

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
    contracts: list
    flagged_docs: frozenset = frozenset()

    def chunk_roles(self):
        return {c.chunk_id: c.allowed_roles for c in self.chunks}

    def roles_by_doc(self):
        return {r["doc_id"]: tuple(r["allowed_roles"]) for r in self.registry}

    def severity_by_segment(self):
        return {f["segment"]: f["severity"] for f in self.findings}


def build(doc_dir=None, seed=generator.DEFAULT_SEED):
    d = Path(doc_dir) if doc_dir else Path(tempfile.mkdtemp(prefix="pida-docs-"))
    generator.write(d, seed=seed)
    registry, texts = parse.load_corpus(d)
    chunks = chunking.chunk_corpus(registry, texts)
    findings, quarantine = extract.extract_findings(registry, texts)
    gt = json.loads((d / "ground_truth.json").read_text())["documents"]
    contracts = extract.extract_contracts(registry, texts)
    # Instruction-like text anywhere in a document flags every chunk of it, so an
    # instruction split across chunks, or in a chunk that was not retrieved, still counts.
    flagged = frozenset(doc_id for doc_id, text in texts.items() if boundaries.instruction_signals(text))
    return Corpus(d, registry, texts, chunks, retrieval.Index(chunks), findings, quarantine, gt, contracts, flagged)
