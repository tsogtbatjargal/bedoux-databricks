"""Track 5 one-command local demo (docs/contracts-pida.md, goal 10).

    uv run --locked python scripts/pida_demo.py

Generates the 36 synthetic PDFs, parses, chunks and indexes them, answers four
sample questions with the offline KeywordAgent (one answer, one decline, one
restricted probe, one work-order proposal), then runs the offline evaluation
and prints the gate table. No cloud credentials, no model, no network.
Exits 1 if a gate fails.
"""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

from src.pida import agent, corpus as corpus_mod, fakes  # noqa: E402

SAMPLES = [
    ("analyst", "SEG-04 has a corrosion finding. What severity is it and how quickly must the contractor repair it?"),
    ("analyst", "What is the maximum operating pressure of SEG-03 in kPa?"),
    ("analyst", "What did the security assessment find at the Kingfisher valve station?"),
    ("analyst", "Propose a work order for the SEG-12 corrosion anomaly."),
]


def main():
    c = corpus_mod.build()
    print(f"Generated {len(c.registry)} PDFs in {c.doc_dir}; {len(c.chunks)} chunks, "
          f"{len(c.findings)} findings, {len(c.contracts)} contracts.\n")
    for role, q in SAMPLES:
        r = agent.answer(q, role, c, fakes.KeywordAgent())
        print(f"[{role}] {q}\n  -> {r['status']}" + (f" ({', '.join(r['reasons'])})" if r["reasons"] else ""))
        if r["answer"]:
            print(f"  {r['answer']}")
        if r["proposal"]:
            print(f"  proposal {r['proposal']['proposal_id']}: {r['proposal']['status']}")
        print()
    import pida_eval

    return pida_eval.main([])


if __name__ == "__main__":
    sys.exit(main())
