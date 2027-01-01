# Track 5 cloud costs

Every billable cloud action in Track 5 is recorded here: what, when, how long it
ran, cost and how it was removed. Amounts from the Azure Cost Management query
API (ActualCost) unless labelled as an estimate.

## Lesson from December 2026: the idle NAT gateway (Track 4)

| Item | Value |
|---|---|
| Subscription | Azure subscription - pay-as-you-go (`90ab58b4-…-b5490d6de15e`). Real money, not student or trial credit. |
| December 2026 total | **CAD 53.27**: NAT gateway CAD 47.93, the NAT gateway's static public IPv4 CAD 5.33, storage under CAD 0.03 |
| November 2026 | about CAD 29.9, of which CAD 1.29 Azure OpenAI eval calls |
| Source | Managed resource group `rg-adp-dev-bedoux-agentic` of the Azure Databricks workspace `adb-adp-dev` |
| Warning | Budget `adp-dev-monthly-50` (CAD 50) sent its 50% alert on 2026-12-22; nothing was done until 2027-01-01 |
| Fix | Workspace deleted 2027-01-01 about 18:55 UTC, which removed the NAT gateway and IP |
| Status | The owner reports the December bill is overdue; it is paid in the Azure portal (Cost Management + Billing), not from this repo |

What happened: creating an Azure Databricks workspace with secure cluster
connectivity (no public IP on cluster nodes) made Azure add a NAT gateway and a
static public IP to the workspace's managed resource group. Both bill every hour
(about CAD 0.07/h together, about CAD 53 a month) whether any cluster runs or
not, and can't be deleted separately; only deleting the workspace removes them.
Track 4 used serverless compute, which doesn't even use them. One pasted summary
called the CAD 5.33 line "Virtual Network"; the meter is "IP Addresses, Standard
IPv4 Static Public IP".

Rules from now on (owner, 2027-01-01):

1. Before creating anything, list what bills **by the hour while idle**: NAT
   gateways, public IPs, VPN/app gateways, VMs, SQL warehouses, Vector Search
   and serving endpoints, Databricks Apps, Lakebase, workspaces with a managed
   network. Prefer per-use services (token-billed model deployments, serverless,
   Free Edition).
2. If an hourly resource is really needed for development, create it for the
   session only and delete it when the work is done, the same day. Record it here.
3. Act on the first budget alert the day it arrives: run the read-only cost check
   in `handoff.md` and find the meter.
4. Keep the budget alert low (the CAD 50 budget's 50% alert is CAD 25).

## M3 real-model evaluation (2027-01-01)

| Item | Value |
|---|---|
| Resource | Deployment `pida-eval-gpt-5-4-mini` (gpt-5.4-mini 2026-03-17, DataZoneStandard, 100K TPM) on `tsogloguli-6913-resource` (westus3) |
| Billing | Per token only ($0.825 / $4.95 per M input/output, Azure Retail Prices API, checked 2027-01-01); no hourly charge |
| Created | 2027-01-01 19:37 UTC |
| Approved cap | `--max-usd 3` for 3 runs × 30 questions plus judges |
| Run | 2027-01-01 19:37–19:41 UTC: 3 runs × 30 questions + 39 judge calls = 279 calls, 217,448 input and 25,633 output tokens |
| Cost | **$0.3063** computed with the checked prices (`budget.py`); the Azure bill had not shown it yet on 2027-01-01 (usage data lags hours) |
| Removed | `az cognitiveservices account deployment delete` at 19:41 UTC; `deployment list` returned `[]`. The account stays (no deployments, no charge) |
| Evidence | `docs/pida/evaluation-results-azure-openai.md`; raw JSON and MLflow traces in the git-ignored `.pida-runs/` |
