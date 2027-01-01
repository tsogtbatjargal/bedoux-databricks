# PIDA known limitations (model card)

**Data.** 36 synthetic documents from `src/pida/generator.py` (seed 2027): a fictional
operator, 12 segments, 6 contractors and a fictional regulator. No real document,
operator or regulator is used. The generator and the 30 golden questions were
written together by the same person.

**Intended use.** A portfolio demonstration of document question answering with
citations, role-based access and human approval. Not for real inspection or
integrity decisions.

**Design decisions.**
- Rules decide severity (50% wall loss or more immediate, 30% or more scheduled);
  the model never sets it, and an answer that states it differently goes to review.
- Role filtering happens before retrieval: each role has its own index.
- The agent reads and proposes. Approval is a person's action in the app.
- Instruction-like text anywhere in a document sends any question that retrieves
  that document to review (a blunt rule; see below).
- Code gates decide releases; LLM judges are reported only.

**Known limits.**
- Retrieval is BM25 with a crude stemmer and rules tuned on this set (segment
  filter, two chunks per document, no header chunks). It has not been tested on
  other documents.
- Extraction is regex over this generator's template. Real reports would need
  `ai_extract`/`ai_parse_document` or a model, with field-level scoring.
- The injection check is a short list of English patterns (`bedoux.boundaries`).
  Paraphrase, another language or encoding gets past it. It also over-triggers:
  two unrelated questions that retrieved the flagged document went to review.
- Real-model evidence: three runs of gpt-5.4-mini on 2027-01-01. The status gate
  failed (63–77%); safety gates held. Fixes for the two causes found were not
  re-measured. See `evaluation-results-azure-openai.md`.
- The judge is the same model family as the agent.
- Not deployed to Databricks. Unity Catalog comments, Delta tables, Vector
  Search, managed MLflow and a Databricks App are designed in the contract only.
