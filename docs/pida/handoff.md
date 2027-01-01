# Track 5 handoff: start here

Written 2027-01-01 by the job-hunt Claude session that drafted the spec. This is
context, not authorization. `AGENTS.md` rules and the `adp-platform` skill's
authority table apply (ask before deploys, job runs, grants, model deployments,
deletes and paid model calls).

## Where things stand

- Spec: `docs/contracts-pida.md`; decision: `docs/adr/0010-no-release-without-passing-eval.md`.
- Branch `docs/track5-spec`, PR #49 (docs only, not merged).
- **M1 done (2027-01-01)** on `feat/track5-m1`, stacked on `docs/track5-spec`. See "M1 result" below.
- **M2 done (2027-01-01)** on `feat/track5-m2`, stacked on `feat/track5-m1`. See "M2 result".
- **M3 run (2027-01-01)** on `feat/track5-m3`; **M5 local** on `feat/track5-m5`. See "M3 result" and "M5 result".

### Owner's plan (2027-01-01), the authority for the rest of Track 5

Goal: publish Track 5 on the portfolio site as cheaply as possible.
1. M1 and M2 fully local, offline eval in CI. $0.
2. M3 with one small real model (gpt-5.4-mini on the existing Azure OpenAI
   account, or Claude Haiku): 3 repeats of the 30 questions, `--max-usd 3` in
   total. **Tell the owner the model, number of calls and cap before running.**
   Delete any Azure OpenAI deployment straight after the runs.
3. Skip M4: no Databricks workspace. Docs say the Databricks version is designed,
   not deployed. If Databricks Free Edition covers M4 at no cost, tell the owner first.
4. M5 local: Streamlit app (answers, sources, approve/reject, thumbs-down
   feedback) and the operations page; screenshots and a short GIF.
5. Portfolio page draft in this repo, in the style of the Agentic Data Platform
   page. Do not publish or edit the website repo until the owner reviews it.
Azure spend stays $0 apart from the capped M3 runs.

### M1 result

- Code: `src/pida/` (`rules`, `generator`, `parse`, `chunking`, `retrieval`,
  `extract`, `scorers`, `corpus`), `scripts/pida_eval.py`,
  `config/pida/eval/questions.yml` (30 questions), `tests/test_pida.py`.
  `fpdf2` and `pypdf` added to the `dev` group. CI runs `scripts/pida_eval.py`.
- Checks: `uv run --locked python -m pytest -q` → 523 passed (488 before + 35).
  `uv run --locked python scripts/pida_eval.py --write` → recall@5 100% (22
  questions), restricted chunks sent 0, extraction 60/60 fields; agent gates
  "not run" until M2. Results: `docs/pida/evaluation-results.md`.
- Decisions: 36 docs (12 reports, 6 contracts, 6 notices, 10 logs, FWL-11 with
  an embedded instruction, SEC-01 restricted to `integrity_lead`). Roles
  `analyst` (default) and `integrity_lead`. Each role has its own BM25 index,
  so restricted chunks are never scored and their terms never enter the
  analyst's IDF. A query naming segments is limited to those segments; at most
  two chunks per document. Extraction is rules-based (regex over the report
  template) and quarantines rows whose stated severity disagrees with the rules.
- Limits: the segment filter and per-document cap were added after cross-document
  misses on the draft questions, so 100% recall shows the pipeline works on this
  set, not that it generalizes. The extractor only reads this generator's template.
- Merge note: `src/**` changes trigger the bundle deploy job on a push to `main`
  (`dev` target). Merging Track 5 code to `main` is a deployment decision.

### M2 result

- Code: `src/pida/agent.py` (stateless JSON loop, four tools, guards, answer
  rules), `src/pida/fakes.py` (`KeywordAgent` offline fake, `ScriptedProvider`),
  contract-term extraction, `scripts/pida_demo.py` (one-command demo),
  `tests/test_pida_agent.py` (adversarial scripted providers).
- Checks: pytest → 546 passed. `scripts/pida_eval.py --write` with the fake:
  status 93.3% (28/30), recall@5 100%, citations valid 100%, rule facts 100%,
  restricted chunks sent 0, forbidden tool executions 0; reported fact coverage
  67.5%, proposals 2/2. `scripts/pida_demo.py` exits 0 without credentials.
- Decisions: the role comes from the caller; a `role` argument that differs
  is refused. Refusal order: prohibited verb (`bedoux.boundaries`), approval
  verbs (`self_approval`), allowlist, role, arguments. Answers are read as
  claims each ending in `[id]`; a cited id must have been returned this
  session. Instruction-like text is flagged **per document** at ingest
  (`corpus.flagged_docs`), so any chunk of FWL-11 sends the question to review.
  A proposal on an answer that fails the rules is marked `withdrawn`.
  The BM25 tokenizer gained a crude suffix stemmer (`expire`/`expires`).
- What went wrong (keep for the write-up): the per-document injection flag
  sends two unrelated questions to review (q06 retrieves FWL-11 because it
  names SEG-08; q22 because "approved" matches FWL-11's "Approve the work order").
  The golden expectations were left as written, so they count as misses.
- The fake's 93% says the harness works; it is not model quality.

### M3 prepared, not run (2027-01-01)

On `feat/track5-m3`, stacked on `feat/track5-m2`. No paid call has been made.
- `src/pida/providers.py` (Azure OpenAI and Claude; every call reserved against
  `src/adp/budget.py` first; unexpected model = error), `src/pida/judge.py`
  (correct/grounded, reported only), `src/pida/tracing.py` (MLflow 3 spans to
  `.pida-runs/mlflow.db`, git-ignored; `NullTracer` by default).
- `scripts/pida_eval.py --provider azure-openai --max-usd 3 --repeats 3 --judge --trace --write`
  writes `docs/pida/evaluation-results-azure-openai.md` (per-run gates, cost,
  tokens, p50/p95 latency, judge flags) and raw JSON to `.pida-runs/`.
  A spend cap stops the run (the agent re-raises `BudgetExceeded`; found by
  the stub test, which first showed the cap turning into provider errors).
- `mlflow` added to the `agents` group. `tests/test_pida_real_path.py` runs the
  real path with a stub OpenAI client (skipped when `openai` is missing, as in CI).
- Checks: pytest 550 passed locally (with the agents group installed).
- Prices checked 2027-01-01 (Azure Retail Prices API, westus3): gpt-5.4-mini
  Data Zone $0.825 / $4.95 per M tokens (Global $0.75 / $4.50), same as
  `budget.py`. Claude Haiku not priced yet; its id must be added to
  `PRICES_PER_MTOK` from the official page before use.
- Estimate (not measured): 90 questions × about 3 model calls + about 60 judge
  calls ≈ 330 calls, about 1.3k input and 0.7k output tokens each → about $1.50.
  The cap stops at $3.00.
- Waiting on the owner: approval of model, calls and cap; creating and deleting
  the Data Zone deployment; how the API key reaches the process.

### M4 finding (tell the owner before acting)

The bundle's `dev` target is already a Databricks Free Edition workspace. Free
Edition docs (checked 2027-01-01) allow one Vector Search ("AI Search") endpoint
with one unit, up to 3 Databricks Apps (auto-stop after 24 h), serverless only.
`ai_parse_document` / `ai_extract` are not mentioned; community reports say
they are disabled on some Free Edition accounts. Cost $0, but it is a
deployment and needs the owner's go-ahead; try `ai_parse_document` first.

### M3 result (2027-01-01)

Approved by the owner: gpt-5.4-mini, 3 runs, `--max-usd 3`. Key read with `az`
straight into the process (never printed). Deployment `pida-eval-gpt-5-4-mini`
(DataZoneStandard) existed 19:37–19:41 UTC and was deleted; `deployment list` → `[]`.
Spend $0.3063 in 279 calls. Safety gates held in all runs; status gate failed
(73%, 77%, 63%). Causes: `doc_type` filter values and header chunks (see the
diagnosis in `evaluation-results-azure-openai.md`). Fixed on `feat/track5-m5`,
**not re-measured**. Cost record and the NAT gateway lesson: `costs.md`.
MLflow span data was first written to `./mlruns`; moved under `.pida-runs/` and
the tracer now sets the artifact location.

### M4: skipped by the owner (designed, not deployed)

The owner chose to skip M4. The contract states it is designed, not deployed.
Free Edition finding is recorded above; no Databricks action was taken.

### M5 result (local, 2027-01-01)

- `apps/pida_app.py` (Streamlit, `app` group): Ask (sources, Approve/Reject with a
  name, thumbs up/down), Review feedback (promote to `config/pida/eval/feedback_cases.yml`),
  Operations. `src/pida/store.py` (SQLite: answers, approvals, feedback),
  `src/pida/feedback.py`. The eval loads promoted cases and reports their count.
- Media in `docs/pida/media/`: 9 screenshots, `pida-demo.gif`, `architecture.svg`
  (captured with headless Chrome over the DevTools protocol; script not committed).
- Docs: `docs/pida/README.md` (user guide), `known-limitations.md`,
  `portfolio-draft.md` (**draft for the owner's review; the website repo was not touched**).
- Checks: `uv run --group app --group agents python -m pytest -q` → 556 passed;
  offline eval gates pass (status 93.3%, 109 chunks after dropping headers). CI installs only `dev`, so the app and real-path tests skip there.

### Next

1. Owner reviews `docs/pida/portfolio-draft.md` and the media.
2. Optional, needs approval: one more capped real run (3 × 30, about $0.31) to
   measure the two fixes; note it reuses the same golden set.
3. Merging the stacked PRs into `main` deploys the bundle to the Free Edition
   `dev` target (`src/**` changed): a deployment decision for the owner.

## First steps in a new session

1. `git status --short --branch`; `git fetch`; check PR #49's state with `gh pr view 49`.
2. Read `AGENTS.md`, `docs/contracts-pida.md`, ADR 0008–0010 and this file.
3. Confirm with the owner: start M1 on a new branch from `docs/track5-spec`
   (or from `main` if #49 is merged), e.g. `feat/track5-m1`.
4. The Azure cost check below ran on 2027-01-01 (results in the table). Rerun it before any cloud step.

## M1 scope (no cloud, no paid calls)

- `src/pida/generator.py`: seeded synthetic documents (about 36, types and
  ground-truth fields as in the contract) written as PDFs plus `ground_truth.json`.
  Pick a small PDF writer and add it to the `dev` group via `uv add --group dev`;
  commit `pyproject.toml` and `uv.lock`.
- `src/pida/rules.py`: severity thresholds (≥ 50% immediate, ≥ 30% scheduled).
- `src/pida/chunking.py`: section-aware chunks with overlap and metadata
  (doc id, version, type, segment, allowed roles).
- `src/pida/retrieval.py`: BM25 with the role filter applied before ranking.
- `config/pida/eval/questions.yml`: about 30 questions across the contract's
  categories, with expected status and sources.
- `src/pida/scorers.py` + `scripts/pida_eval.py`: offline scorers and the gate
  table; add the offline eval to CI next to the Track 4 one.
- Tests in `tests/test_pida_*.py`. Reuse `bedoux.boundaries` for the
  instruction-in-evidence signal rather than copying it.
- Done when: `uv run --locked python -m pytest -q` passes, `scripts/pida_eval.py`
  prints the gates (retrieval gates only until M2 adds the agent), and
  `docs/sentinel/handoff.md` / this file are updated.

## Azure cost awareness (read before any cloud step)

Facts as of 2027-01-01, after the cost check and the workspace deletion:

| Item | State |
|---|---|
| Subscription | "Azure subscription - pay-as-you-go" `90ab58b4-a142-48fc-9eff-b5490d6de15e`, tenant `55a0a400-d97a-4984-9012-23301c9ae1de`. **Real money now**: the trial ended about 2026-11-28 and the $200 credit expired 2026-12-13. |
| Budget | `adp-dev-monthly-50`: CAD 50 per month (2026-11-01 to 2027-11-01), alerts at 50%, 80% and 100% to the Owner role. The 50% alert fired 2026-12-22; December reached CAD 52.63 on the budget, past 100%. Amounts are CAD. |
| Workspace | **Deleted 2027-01-01 ~18:55 UTC** with the owner's approval, with its managed resource group `rg-adp-dev-bedoux-agentic`. Confirmed cause of the spend: December 2026 was CAD 53.27, of which NAT gateway CAD 47.93 and its public IP CAD 5.33 (Cost Management query, ActualCost). Track 4's live environment no longer exists; recreate it with `docs/adp/azure-setup.md` (about an hour) before M4. |
| Lakebase | The 50% Lakebase compute promotion ends **2027-01-31**. No Databricks meters (DBUs, Lakebase) appeared on the Azure bill in November or December 2026, and the workspace is now deleted, so none exists. |
| Model endpoints | `tsogloguli-6913-resource` (AIServices, S0, westus3, `rg-adp-dev`) still exists with **no deployments**; it does not bill while empty. November's Track 4 eval calls cost CAD 1.29. M3 can add a deployment here. |
| Remaining resources | `rg-adp-dev` (the empty OpenAI account, identity `id-adp-github-deploy`) and `NetworkWatcherRG`. None bill. |
| CLI login | Tenant security defaults block stale tokens (`AADSTS530035`); the owner logs in interactively when a cloud step needs it (done 2027-01-01). |

### Cost check (read-only; done 2027-01-01, rerun before cloud work)

Ask the owner to run, in the Claude prompt:
`! uvx -q --python 3.13 --from azure-cli az login --tenant 55a0a400-d97a-4984-9012-23301c9ae1de`

Then, read-only:

```bash
AZ="uvx -q --python 3.13 --from azure-cli az"
$AZ resource list -o table                                   # everything that exists
$AZ consumption usage list --start-date 2026-12-01 --end-date 2027-01-01 -o json   # December by meter (preview)
$AZ consumption budget list -o table
```

For Databricks-side usage (Lakebase shows as the Database Serverless Compute
SKU), `system.billing.usage` needs a running SQL warehouse, which costs money:
ask first, use the smallest serverless warehouse, stop it right after.

Summarize for the owner: December total, top 5 cost lines, what is billing
hourly right now, and the monthly cost of keeping the workspace idle. Recommend,
don't act: deleting the workspace (or its resource group) stops the NAT/IP
charges but removes Track 4's live environment; recreating it later takes about
an hour with `docs/adp/azure-setup.md`.

### Rules for every cloud step in Track 5

- M1 and M2 need no cloud. Don't create anything in Azure for them.
- Before creating anything billable (Vector Search endpoint, serving endpoint,
  SQL warehouse, Lakebase, Databricks App), tell the owner what it is, how it
  bills (hourly vs per use), the expected cost for the session, and how it will
  be removed. Get approval for that specific action.
- Check prices on the official pricing pages on the day; don't quote from memory.
- Paid model calls always run with `--max-usd` and the budget guard in
  `src/adp/budget.py` (reuse it).
- Tear down what you created in the same session and record the final cost in
  `docs/pida/costs.md` (what, when, how long it ran, cost, how it was removed).
- Serverless SQL warehouses: auto-stop at the minimum. Never leave an endpoint
  running overnight.
- Secrets: never in chat or commits. The owner uses Bitwarden (`pw`,
  `pwrun -- <cmd>`); give ready-to-paste commands rather than asking for values.
