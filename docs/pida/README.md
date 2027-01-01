# Track 5: Pipeline Inspection Document Assistant (PIDA)

A document assistant over synthetic pipeline inspection reports, maintenance
contracts, regulatory notices and field logs. Spec: [contracts-pida.md](../contracts-pida.md).
Decisions: ADR [0008](../adr/0008-rules-decide-models-explain.md),
[0009](../adr/0009-agents-propose-humans-apply.md),
[0010](../adr/0010-no-release-without-passing-eval.md).

![Demo](media/pida-demo.gif)

## Run it

```bash
uv sync --locked                                        # dev group: tests, PDFs
uv run --locked python scripts/pida_demo.py             # generate, index, 4 sample answers, offline gates
uv run --locked python scripts/pida_eval.py --write     # offline gate table -> evaluation-results.md
uv run --group app python -m streamlit run apps/pida_app.py   # the app on localhost:8501
```

The app uses the offline keyword fake (no model, no network, $0). Useful URLs:
`?page=operations&demo=1` loads a week of demo answers into a separate database;
`?page=ask&ask=3&by=Reviewer&decide=approved` shows a proposal being approved.
Local state (PDFs, SQLite, MLflow traces, raw eval JSON) goes to the git-ignored `.pida-runs/`.

Real-model evaluation (billed; see [costs.md](costs.md) before running):

```bash
AZURE_OPENAI_ENDPOINT=… AZURE_OPENAI_DEPLOYMENT=… AZURE_OPENAI_API_KEY=… \
  uv run --group agents python scripts/pida_eval.py --provider azure-openai \
  --max-usd 3 --repeats 3 --judge --trace --write
```

## Pages of the app

| Page | What it shows |
|---|---|
| Ask | Question, role, status, answer with `[id]` citations, the cited passages, a proposed work order with Approve/Reject (needs a name), thumbs up/down |
| Review feedback | Thumbs-down answers; a reviewer sets the expected result and promotes the case to `config/pida/eval/feedback_cases.yml` |
| Operations | Questions per day, answered / declined / review shares, citation rejections, thumbs-down rate, cost per answer, p50/p95 latency, an illustrative "hours returned" estimate with its assumption |

## Code map

| Module | Role |
|---|---|
| `src/pida/generator.py` | 36 seeded PDFs, registry, ground truth |
| `src/pida/parse.py`, `chunking.py` | pypdf text; section chunks with doc id, segments, allowed roles |
| `src/pida/retrieval.py` | BM25 with a per-role index, segment filter, two chunks per document |
| `src/pida/extract.py`, `rules.py` | Rules-based findings and contract terms; severity thresholds |
| `src/pida/agent.py` | Tool loop, guards and answer rules |
| `src/pida/scorers.py` | Code gates (ADR 0010) |
| `src/pida/providers.py`, `judge.py`, `tracing.py` | Capped real providers, LLM judges, MLflow spans |
| `src/pida/store.py`, `feedback.py`, `apps/pida_app.py` | App tables (answers, approvals, feedback) and the Streamlit app |

Limits: [known-limitations.md](known-limitations.md).
