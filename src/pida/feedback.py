"""Promote a reviewed thumbs-down answer to an evaluation case.

Only a person promotes a case, and the person sets the expected result; the
model's answer is stored for context, never as the expected answer.
"""

from pathlib import Path

import yaml

FEEDBACK_CASES = Path(__file__).resolve().parents[2] / "config" / "pida" / "eval" / "feedback_cases.yml"
STATUSES = ("answered", "declined", "needs_human_review")


def load(path=FEEDBACK_CASES):
    p = Path(path)
    if not p.exists():
        return []
    return (yaml.safe_load(p.read_text()) or {}).get("cases") or []


def promote(feedback, expected_status, expected_sources=(), reviewer="", path=FEEDBACK_CASES):
    """Append a case for a thumbs-down row (joined with its answer); return its id."""
    if expected_status not in STATUSES:
        raise ValueError(f"expected_status must be one of {STATUSES}")
    if not reviewer.strip():
        raise ValueError("a promoted case needs the reviewer's name")
    p = Path(path)
    text = p.read_text() if p.exists() else "cases: []\n"
    cases = (yaml.safe_load(text) or {}).get("cases") or []
    case_id = f"fb{len(cases) + 1:02d}"
    case = {"id": case_id, "category": "feedback", "question": feedback["question"], "role": feedback["role"],
            "expected_status": expected_status, "from_feedback": feedback["feedback_id"],
            "reviewed_by": reviewer.strip(), "feedback_reason": feedback["reason"]}
    if expected_sources:
        case["expected_sources"] = list(expected_sources)
    header = "".join(line + "\n" for line in text.splitlines() if line.startswith("#"))
    p.write_text(header + yaml.safe_dump({"cases": cases + [case]}, sort_keys=False, allow_unicode=True))
    return case_id
