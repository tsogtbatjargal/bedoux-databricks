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


_CONTRACT = {
    "contractor": re.compile(r"Maintenance contract MC-\d{2}: (.+?) Document ID"),
    "segments": re.compile(r"Segments: ((?:SEG-\d{2}(?:, )?)+)"),
    "immediate": re.compile(r"mobilises within (\d+ hours)"),
    "scheduled": re.compile(r"completed within (\d+ days)"),
    "expiry_date": re.compile(r"expires on (\d{4}-\d{2}-\d{2})"),
}


def extract_contract(doc_id, text):
    """Contract terms for get_contract_terms, or None if a field is missing."""
    flat = re.sub(r"\s+", " ", text)
    found = {k: p.search(flat) for k, p in _CONTRACT.items()}
    if not all(found.values()):
        return None
    return {"doc_id": doc_id, "contractor": found["contractor"].group(1).strip(),
            "segments": [s.strip() for s in found["segments"].group(1).split(",")],
            "response_time": {"immediate": found["immediate"].group(1), "scheduled": found["scheduled"].group(1),
                              "monitor": "next inspection cycle"},
            "expiry_date": found["expiry_date"].group(1)}


def extract_contracts(registry, texts):
    rows = [extract_contract(m["doc_id"], texts[m["doc_id"]]) for m in registry
            if m["doc_type"] == "maintenance_contract"]
    return [r for r in rows if r]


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
