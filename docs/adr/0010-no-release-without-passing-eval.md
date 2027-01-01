# ADR 0010: No release without a passing evaluation

Status: proposed (Track 5), 2027-01-01

## Context
Track 4 evaluated its agent after it was built. For a document assistant the
failure modes (a wrong citation, a restricted document leaking, a made-up
threshold) are easier to prevent if the checks exist before the agent does.

## Decision
The Track 5 evaluation set and its code scorers are written before the agent
(milestone M1). A change that touches `src/pida` must pass the offline
evaluation gates in CI. Code scorers decide (status, recall@5, citation
validity, rule-equal facts, restricted-chunk exposure, forbidden tools). LLM
judges (correctness, groundedness) are reported and reviewed by a person, never
used as a gate, because they vary between runs and judge the same kind of
output they are meant to check.

## Consequences
- The agent cannot be "improved" by weakening a code check without a visible
  change to the gate file.
- Real-model results are published with repeats and cost, not as a single run.
- Writing the evaluation first slows the first demo. That is the accepted cost.
