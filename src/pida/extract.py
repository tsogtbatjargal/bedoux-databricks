"""Rules-based extraction of inspection fields from parsed report text.

The local stand-in for ai_extract. It reads the sentences the report
template uses, so it proves the pipeline shape and the field-level scoring,
not that extraction works on real reports. Severity is recomputed by the
rules from the extracted wall loss, never read from the document's own
classification: rows where the two disagree go to quarantine.
"""

import re

from . import rules

_PATTERNS = {
    "segment": re.compile(r"Segments: (SEG-\d{2})"),
    "inspection_date": re.compile(r"was run on (\d{4}-\d{2}-\d{2})"),
    "anomaly_type": re.compile(r"Anomaly type: ([a-z]+)\."),
    "max_wall_loss_pct": re.compile(r"Maximum wall loss: (\d+(?:\.\d+)?)%"),
    "stated_severity": re.compile(r"Severity classification: ([a-z]+)\."),
}
FIELDS = ("segment", "inspection_date", "anomaly_type", "max_wall_loss_pct", "severity")


def extract_inspection(doc_id, text):
    """(row, None) for a valid report, (None, quarantine_row) otherwise."""
    flat = re.sub(r"\s+", " ", text)
    row, missing = {"doc_id": doc_id}, []
    for name, pat in _PATTERNS.items():
        m = pat.search(flat)
        if m:
            row[name] = m.group(1)
        else:
            missing.append(name)
    if missing:
        return None, {"doc_id": doc_id, "reason": "missing_fields", "fields": missing}
    try:
        row["max_wall_loss_pct"] = float(row["max_wall_loss_pct"])
        row["severity"] = rules.severity(row["max_wall_loss_pct"])
    except ValueError as exc:
        return None, {"doc_id": doc_id, "reason": "invalid_value", "detail": str(exc)}
    stated = row.pop("stated_severity")
    if stated != row["severity"]:
        return None, {"doc_id": doc_id, "reason": "severity_disagrees_with_rules",
                      "stated": stated, "rules": row["severity"]}
    return row, None


def extract_findings(registry, texts):
    """(findings, quarantine) for every inspection report in the corpus."""
    findings, quarantine = [], []
    for meta in registry:
        if meta["doc_type"] != "inspection_report":
            continue
        row, bad = extract_inspection(meta["doc_id"], texts[meta["doc_id"]])
        (findings if row else quarantine).append(row or bad)
    return findings, quarantine


def field_accuracy(findings, ground_truth):
    """Field-level exact match against the generator's ground truth."""
    total = correct = 0
    wrong = []
    for row in findings:
        truth = ground_truth[row["doc_id"]]
        for f in FIELDS:
            total += 1
            if row.get(f) == truth.get(f):
                correct += 1
            else:
                wrong.append((row["doc_id"], f, row.get(f), truth.get(f)))
    return {"fields": total, "correct": correct, "accuracy": correct / total if total else 0.0,
            "mismatches": wrong}
