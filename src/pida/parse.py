"""PDF text extraction for the local path (Databricks uses ai_parse_document)."""

from pathlib import Path


def pdf_text(path):
    from pypdf import PdfReader  # dev dependency

    reader = PdfReader(str(path))
    return "\n".join((page.extract_text() or "") for page in reader.pages)


def load_corpus(doc_dir):
    """(registry rows, {doc_id: parsed text}) from a generator output directory."""
    import json

    d = Path(doc_dir)
    registry = json.loads((d / "documents.json").read_text())["documents"]
    return registry, {row["doc_id"]: pdf_text(d / row["file"]) for row in registry}
