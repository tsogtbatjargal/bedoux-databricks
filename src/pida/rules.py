"""Severity rules for Track 5 (docs/contracts-pida.md). Rules decide; a model
never sets severity (ADR 0008). Every answer's severity and threshold facts
are checked against these values.
"""

IMMEDIATE_MIN_PCT = 50.0
SCHEDULED_MIN_PCT = 30.0

SEVERITIES = ("immediate", "scheduled", "monitor")

ACTIONS = {
    "immediate": "Excavate and repair; reduce operating pressure until repaired.",
    "scheduled": "Schedule a dig and repair within the contract response time.",
    "monitor": "No repair; reassess at the next in-line inspection.",
}


def severity(wall_loss_pct):
    """Severity for a maximum wall loss in percent of nominal wall thickness."""
    if wall_loss_pct is None or isinstance(wall_loss_pct, bool):
        raise ValueError("wall loss must be a number")
    pct = float(wall_loss_pct)
    if not 0.0 <= pct <= 100.0:
        raise ValueError(f"wall loss {pct} is outside 0-100%")
    if pct >= IMMEDIATE_MIN_PCT:
        return "immediate"
    if pct >= SCHEDULED_MIN_PCT:
        return "scheduled"
    return "monitor"


def recommended_action(sev):
    return ACTIONS[sev]


def threshold_facts():
    """The facts an answer may state about thresholds, as the rules define them."""
    return {"immediate_min_pct": IMMEDIATE_MIN_PCT, "scheduled_min_pct": SCHEDULED_MIN_PCT}
