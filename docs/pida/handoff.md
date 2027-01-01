# Track 5 handoff: start here

Written 2027-01-01 by the job-hunt Claude session that drafted the spec. This is
context, not authorization. `AGENTS.md` rules and the `adp-platform` skill's
authority table apply (ask before deploys, job runs, grants, model deployments,
deletes and paid model calls).

## Where things stand

- Spec: `docs/contracts-pida.md`; decision: `docs/adr/0010-no-release-without-passing-eval.md`.
- Branch `docs/track5-spec`, PR #49 (docs only, not merged). 488 tests pass.
- Nothing of Track 5 is implemented. Next milestone: **M1**, local only.
- Why it exists: the owner is interviewing for an AI engineer role built on Azure,
  Databricks and Fabric. Track 5 should show document AI, RAG, evaluation first,
  tracing, least privilege and human approval. Keep it honest: personal project,
  synthetic data.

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
