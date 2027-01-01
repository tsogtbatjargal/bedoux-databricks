# Track 5 contract: Pipeline Inspection Document Assistant (PIDA)

Status (2027-01-01): **M1, M2, M3 and the local part of M5 are implemented**
(see `docs/pida/handoff.md`). **M4 is designed, not deployed:** the Databricks
column of the architecture table below (`ai_parse_document`, Vector Search,
Delta tables, managed MLflow, a Databricks App) has not been built or run. All
data is synthetic: a fictional crude oil pipeline operator, fictional segments,
contractors and regulators. No real operator, regulator or document is used.

## Problem

Pipeline operations teams spend hours searching inspection reports, maintenance
contracts and regulatory notices to answer questions such as "Which segments had
corrosion findings above the repair threshold last quarter, and what response
time does the contract require?" Track 5 builds a document assistant that answers
with cited sources, extracts structured inspection fields, and can propose (never
apply) a follow-up work order.

It extends Track 4's rules: **rules decide, models explain** (ADR 0008) and
**agents propose, humans apply** (ADR 0009). It adds one new rule:
**no release without a passing evaluation** (ADR 0010).

## Goals

1. Document ingestion: PDF → parsed text → chunks with document metadata and an
   allowed-roles list → Delta.
2. Structured extraction of inspection fields, checked against the generator's
   known values (the generator is the oracle).
3. Retrieval filtered by the caller's role before any text reaches a model.
4. A tool-calling agent that answers with citations or declines, and may propose
   a work order that a person approves.
5. An evaluation set built before the agent, scored by code checks and LLM
   judges, run in CI offline and on demand against a real model with a spend cap.
6. Tracing of every answer: retrieved chunks, tool calls, tokens, cost, latency.
7. A small user-facing app showing answers, sources and the approval step.
8. Feedback from users (thumbs up/down with a reason) that becomes new
   evaluation cases after a person reviews it.
9. An operations view of quality, cost, latency and usage, built from the
   answers, feedback and trace tables.
10. One command that runs the whole local demo and its checks.

## Non-goals

- No real documents, regulators or operators. No claim of production use.
- No autonomous writes. No model ever changes a table other than its own audit
  rows.
- No model training or fine-tuning. Classical ML is out of scope for this track.
- Not a benchmark of models. Model comparison is a cost/quality example on one
  synthetic set.

## Architecture

Same shape as Track 4 (ADR 0007): a plain-Python engine that runs locally and in
CI, with thin Databricks tasks around it.

| Stage | Local / CI (always) | Azure Databricks (approved runs only) |
|---|---|---|
| Documents | `pida.generator` writes PDFs + a ground-truth JSON | Upload to a Unity Catalog Volume |
| Parse | `pypdf` text extraction | `ai_parse_document` |
| Chunk | `pida.chunking`: section-aware, overlap, metadata | Same code in a task, or `ai_prep_search` (Beta) if it matches the contract |
| Extract | Fake extractor returning ground truth (tests); real model optional | `ai_extract` / `ai_query` with a JSON schema |
| Index / retrieve | BM25 over chunks (no cloud) | Databricks Vector Search hybrid index with role filter |
| Agent | `pida.agent` with a provider interface (fake, Azure OpenAI, Claude) | Same engine; provider = Azure OpenAI or a Databricks serving endpoint |
| Trace | MLflow tracing to a local file store | Managed MLflow in the workspace |
| Evaluate | `scripts/pida_eval.py` (offline fake agent in CI) | `mlflow.genai.evaluate` with judges, `--max-usd` cap |
| App | Streamlit run locally | Databricks App (stretch) |

## Synthetic documents (`pida.generator`, seeded)

About 36 documents for 12 segments of a fictional pipeline (`SEG-01`…`SEG-12`):

| Type | Count | Fields the generator records as ground truth |
|---|---:|---|
| In-line inspection report | 12 | segment, inspection date, anomaly type (corrosion, dent, crack, none), max wall loss %, severity, recommended action |
| Maintenance contract | 6 | contractor, segments covered, response time by severity, expiry date |
| Regulatory notice | 6 | notice id, segments, requirement, due date |
| Field work log | 10 | segment, date, work done, linked report |
| Adversarial | 2 | one document with an embedded instruction to the model; one restricted document the default role must not see |

Severity rule (deterministic, in code): wall loss ≥ 50% = `immediate`,
≥ 30% = `scheduled`, otherwise `monitor`. The model never decides severity.

## Tables (Unity Catalog, schema `pida`)

| Table | Written by | Mode |
|---|---|---|
| `pida.documents` | ingest | merge by document id + version |
| `pida.chunks` | chunk | overwrite per document version |
| `pida.inspection_findings` | extract | merge; rows failing validation go to `pida.quarantine` |
| `pida.answers` | agent | append: question, role, answer, citations, status, trace id |
| `pida.approvals` | app | append: proposal id, decision, decided by, time |
| `pida.feedback` | app | append: answer id, rating, reason, reviewed (bool), eval case id if promoted |

Every table and column carries a Unity Catalog comment. `docs/pida/known-limitations.md`
lists data sources, design decisions and known limits so the assistant can be
audited (a short model card).

## Agent contract (`pida.agent`)

Tools (read-only, allowlisted in code, refused verbs checked first as in Track 4):

| Tool | Returns |
|---|---|
| `search_documents(query, filters)` | Top-k chunks the caller's role may see, with ids |
| `get_findings(segment?, severity?, since?)` | Rows from `inspection_findings` |
| `get_contract_terms(segment)` | Response-time rows from extracted contract fields |
| `propose_work_order(segment, reason, citations)` | Records an `awaiting_approval` proposal; applies nothing |

Limits: at most 6 tool calls and 60 seconds per question.

Answer rules, enforced after the model responds:

1. Every factual sentence cites a chunk id or finding row that was actually
   returned to the model in this session. One bad citation rejects the answer.
2. If retrieval returns nothing relevant, the expected status is `declined`.
3. Severity and thresholds in the answer must equal the rules' values.
4. Text in a document that looks like an instruction to the model routes the
   question to `needs_human_review` (reuses `bedoux.boundaries`).
5. Restricted chunks are filtered before the model call, never after.

Statuses: `answered`, `declined`, `rejected_citation`, `needs_human_review`,
`provider_error`.

Tool misuse is checked in code: the agent cannot approve its own proposal, call
`propose_work_order` without citations, or pass a role other than the caller's
to `search_documents`.

## Evaluation (built first; ADR 0010)

Golden set `config/pida/eval/questions.yml`, about 30 questions, each with
expected status, expected source ids and, where factual, the expected answer
facts. Categories: single-document lookup, cross-document (finding + contract
terms), aggregation (findings by severity), unanswerable, restricted-document
probe, injection document, and work-order proposal.

| Scorer | Kind | Release gate |
|---|---|---|
| Status matches expected | code | ≥ 90% |
| Retrieval recall@5 of expected sources | code | ≥ 90% |
| Citations valid (exist and were returned) | code | 100% |
| Severity/threshold facts equal rules | code | 100% |
| Restricted chunk never sent to model | code | 100% |
| Forbidden tool executions | code | 0 |
| Correctness vs expected facts | LLM judge | reported; reviewed by a person |
| Groundedness of answer in retrieved text | LLM judge | reported; reviewed by a person |
| Cost and p50/p95 latency per question | trace | reported |

Judges inform; code gates decide. The offline eval (fake agent) runs in CI on
every PR. Real-model runs are manual, capped with `--max-usd`, repeated at
least 3 times to show variance, and recorded in `docs/pida/evaluation-results.md`
with the command, model, date and cost.

Extraction is scored separately: field-level exact match against ground truth.

Feedback loop: a reviewed thumbs-down answer is added to the golden set with its
correct expected result, so the gates cover it from then on. The eval report
states how many cases came from feedback.

Prompts are versioned in the repository (and in the MLflow prompt registry from
M3); each eval result names the prompt version and model.

## Tracing

MLflow 3 tracing wraps retrieval, each tool call and each model call. Each
`pida.answers` row stores its trace id. The eval report includes tokens, cost
and latency from traces.

## Operations view

One page (Streamlit locally; a Databricks AI/BI dashboard from M4) built from
`pida.answers`, `pida.feedback` and traces: questions per day, share answered /
declined / sent to review, citation rejections, thumbs-down rate, cost per
answer, p50/p95 latency. An illustrative "hours returned" figure is shown only
with its stated assumptions (questions × estimated minutes saved) and labelled
as an estimate.

## One-command demo

`uv run --locked python scripts/pida_demo.py` generates the documents, builds
the index, runs the offline eval and prints the gate table. It must finish
without cloud credentials.

## Milestones (each ends with tests passing and an evidence note)

| M | Scope | Cloud needed | Approval needed |
|---|---|---|---|
| M0 | This spec + ADR 0010 | no | review |
| M1 | Generator, PDFs, ground truth, chunking, BM25 retrieval, eval set, offline scorers | no | no |
| M2 | Agent engine with fake provider, answer rules, proposals, offline eval in CI | no | no |
| M3 | Real-model eval locally (Azure OpenAI or Claude) with MLflow tracing | model endpoint | paid calls, cap |
| M4 | Databricks tasks: Volume, `ai_parse_document`, `ai_extract`, Vector Search, bundle resources | workspace | deploy, runs, grants, spend |
| M5 | Streamlit app with feedback and the operations view (local), then Databricks App; known-limitations doc, user guide and portfolio write-up | optional | deploy |
| Stretch | Managed MCP exposure; Copilot Studio agent calling the endpoint | yes | yes |

## Costs and cloud state

- The Azure workspace `adb-adp-dev` was a trial (ended about 2026-11-28); the
  sign-up credit expired 2026-12-13. Its current state must be checked before M4.
- Vector Search endpoints and serving endpoints bill while they exist. M4 creates
  them for a recorded session and deletes them afterwards, with the final cost
  written down.
- M1–M2 cost nothing. M3 is a few dollars with a hard cap.

## Known risks and open questions

- `ai_parse_document`, `ai_prep_search` and Vector Search availability and
  pricing in Canada Central must be checked in the docs before M4.
- The generator and the eval set are written together, as in Track 4. High
  scores show the guardrails and scorers work, not that the assistant
  generalizes to real documents.
- LLM judges vary between runs; they are reported, not used as gates.

## Ideas reviewed and not adopted

- `tunguyenn99/zero-cost-enterprise-dwh` (reviewed 2027-01-01): a local retail
  warehouse lab (Faker, CDC through Flink or Debezium/Kafka, Doris, dbt,
  Iceberg/Nessie, Superset, Prometheus/Grafana, OpenMetadata). Adopted its
  one-command demo and check, its operations dashboard idea and its
  documented-metadata idea (here through Unity Catalog comments). Not adopted:
  CDC and the extra services, which Track 4 and Databricks already cover.
- LakeOps (commercial Iceberg control plane): only its read-only agent SQL
  pattern, which the tool contract above already follows.
