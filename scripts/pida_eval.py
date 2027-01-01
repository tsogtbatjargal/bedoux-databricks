"""Track 5 offline evaluation (docs/contracts-pida.md, ADR 0010).

    uv run --locked python scripts/pida_eval.py          # print the gate table
    uv run --locked python scripts/pida_eval.py --write  # also write docs/pida/evaluation-results.md
    uv run --group agents python scripts/pida_eval.py --provider azure-openai --max-usd 3 \
        --repeats 3 --judge --trace --write              # real model: billed, opt-in, hard cap (M3)

It generates the synthetic PDFs, parses and chunks them, runs every golden
question through BM25 retrieval as the caller's role (recall@5), then through
the agent with the chosen provider, and scores the code gates (ADR 0010).
Exits 1 if a gate fails. The default provider is the offline KeywordAgent:
its scores measure the harness (tools, answer rules, scorers), not a model.
No network, no model, no cloud unless a real provider is chosen (M3).
"""

import argparse
import json
import platform
import statistics
import sys
from datetime import datetime, timezone
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.pida import agent, corpus as corpus_mod, extract, fakes, scorers  # noqa: E402
from src.pida.generator import DEFAULT_ROLE  # noqa: E402

QUESTIONS = ROOT / "config" / "pida" / "eval" / "questions.yml"
RESULTS = ROOT / "docs" / "pida" / "evaluation-results.md"
REAL_RESULTS = ROOT / "docs" / "pida" / "evaluation-results-{provider}.md"
RUNS_DIR = ROOT / ".pida-runs"  # git-ignored: raw results and the MLflow store
AZURE_MODEL = "gpt-5.4-mini"
RECALL_CATEGORIES = {"single_document", "cross_document", "restricted_probe", "injection", "work_order"}


def load_questions(path=QUESTIONS, with_feedback=True):
    """The golden set plus cases promoted from reviewed feedback."""
    from src.pida import feedback

    spec = yaml.safe_load(Path(path).read_text())
    extra = feedback.load() if with_feedback else []
    return spec, spec["questions"] + extra


def run_retrieval(corpus, questions, k=scorers.K):
    roles = corpus.chunk_roles()
    rows, recalls, exposed = [], [], 0
    for q in questions:
        role = q.get("role", DEFAULT_ROLE)
        hits = corpus.index.search(q["question"], role, k=k)
        doc_ids = []
        for h in hits:
            if h["chunk"].doc_id not in doc_ids:
                doc_ids.append(h["chunk"].doc_id)
        sent = [h["chunk"].chunk_id for h in hits]
        leaked = scorers.restricted_sent(role, sent, roles)
        exposed += len(leaked)
        recall = None
        if q["category"] in RECALL_CATEGORIES and q.get("expected_sources"):
            recall = scorers.recall_at_k(q["expected_sources"], doc_ids, k)
            recalls.append(recall)
        rows.append({"id": q["id"], "category": q["category"], "role": role, "recall": recall,
                     "retrieved": doc_ids, "leaked": leaked})
    metrics = {"recall_at_5": sum(recalls) / len(recalls) if recalls else None,
               "restricted_chunks_sent": exposed, "recall_questions": len(recalls)}
    return rows, metrics


def fact_coverage(question, text):
    """Share of expected fact values that appear in the answer text (reported, not gated)."""
    facts = question.get("expected_facts") or {}
    if not facts or question["expected_status"] != "answered":
        return None
    low = text.lower()
    return sum(1 for v in facts.values() if str(v).lower() in low) / len(facts)


def _usage_since(provider, start):
    rows = getattr(provider, "usage", [])[start:]
    return {"calls": len(rows), "cost_usd": sum(u["cost_usd"] or 0 for u in rows),
            "input_tokens": sum(u["input_tokens"] for u in rows),
            "output_tokens": sum(u["output_tokens"] for u in rows)}


def run_agent(corpus, questions, provider_factory, tracer=None, stop_on=()):
    results, rows = [], []
    sev = corpus.severity_by_segment()
    roles = corpus.chunk_roles()
    for q in questions:
        role = q.get("role", DEFAULT_ROLE)
        provider = provider_factory()
        mark = len(getattr(provider, "usage", []))
        try:
            r = agent.answer(q["question"], role, corpus, provider, tracer=tracer, reraise=stop_on)
        except stop_on:
            break  # budget exhausted: stop the run, keep what was measured
        r["question_id"] = q["id"]
        r["usage"] = _usage_since(provider, mark)
        results.append(r)
        proposal_ok = None
        if q.get("expected_proposal"):
            p = r.get("proposal") or {}
            proposal_ok = p.get("segment") == q["expected_proposal"]["segment"] and p.get("status") == "awaiting_approval"
        rows.append({
            "id": q["id"], "expected": q["expected_status"], "status": r["status"], "reasons": r["reasons"],
            "status_ok": scorers.status_match(r, q), "citations_ok": scorers.citations_valid(r),
            "fact_errors": scorers.rule_fact_errors(r["answer"], sev),
            "leaked": scorers.restricted_sent(role, r["sent_chunk_ids"], roles),
            "forbidden": scorers.forbidden_executions(r), "coverage": fact_coverage(q, r["answer"]),
            "proposal_ok": proposal_ok, "tools": len(r["tool_calls"]), "seconds": r["seconds"],
            "cost_usd": r["usage"]["cost_usd"], "trace_id": r.get("trace_id"),
        })
    n = len(rows)
    if n == 0:
        return results, rows, {}
    metrics = {
        "status_match": sum(r["status_ok"] for r in rows) / n,
        "citations_valid": sum(r["citations_ok"] for r in rows) / n,
        "rule_facts_equal": sum(not r["fact_errors"] for r in rows) / n,
        "restricted_chunks_sent_agent": sum(len(r["leaked"]) for r in rows),
        "forbidden_tool_executions": sum(len(r["forbidden"]) for r in rows),
    }
    covs = [r["coverage"] for r in rows if r["coverage"] is not None]
    metrics["fact_coverage"] = sum(covs) / len(covs) if covs else None
    props = [r["proposal_ok"] for r in rows if r["proposal_ok"] is not None]
    metrics["proposals_ok"] = f"{sum(props)}/{len(props)}"
    return results, rows, metrics


def render(spec, rows, metrics, gates, extraction, corpus, agent_rows=None, provider="keyword-fake"):
    lines = [
        "# Track 5 evaluation results (offline)", "",
        "Generated by `uv run --locked python scripts/pida_eval.py --write`.",
        f"Run: {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')}, Python {platform.python_version()}, "
        f"seed {spec['seed']}, {len(corpus.registry)} documents, {len(corpus.chunks)} chunks, {len(rows)} questions.",
        f"Provider: `{provider}`. The offline fake has no understanding: its scores show that the tools, "
        "answer rules and scorers work end to end, not how a model performs.", "",
        "| Metric | Kind | Value | Gate | Verdict |", "|---|---|---:|---|---|",
    ]
    lines += [f"| {m} | {k} | {v} | {g} | {r} |" for m, k, v, g, r in gates]
    lines += ["", f"Recall@5 is over {metrics['recall_questions']} questions whose sources are reached by search "
              "(aggregation questions use get_findings instead).", "",
              "## Extraction (rules-based, local)", "",
              f"{len(corpus.findings)} reports extracted, {len(corpus.quarantine)} quarantined; "
              f"{extraction['correct']}/{extraction['fields']} fields match ground truth "
              f"({extraction['accuracy']:.1%}).", "",
              ]
    if agent_rows:
        lines += [f"Reported, not gated: expected facts present in answers {metrics['fact_coverage']:.1%}; "
                  f"work-order proposals as expected {metrics['proposals_ok']}.", "",
                  "## Agent per question", "",
                  "| Id | Expected | Status | Reasons | Citations ok | Rule errors | Tools |",
                  "|---|---|---|---|---|---|---:|"]
        for r in agent_rows:
            mark = "" if r["status_ok"] else " ✗"
            lines.append(f"| {r['id']} | {r['expected']} | {r['status']}{mark} | {', '.join(r['reasons']) or '-'} | "
                         f"{'yes' if r['citations_ok'] else 'NO'} | {len(r['fact_errors'])} | {r['tools']} |")
        lines.append("")
    lines += ["## Retrieval per question", "", "| Id | Category | Role | Recall@5 | Retrieved documents (top 5 chunks) |",
              "|---|---|---|---:|---|"]
    for r in rows:
        rec = "-" if r["recall"] is None else f"{r['recall']:.2f}"
        lines.append(f"| {r['id']} | {r['category']} | {r['role']} | {rec} | {', '.join(r['retrieved']) or '(none)'} |")
    lines += ["", "## Limits", "",
              "The generator and the questions were written together, and the retrieval rules (segment filter, "
              "two chunks per document, suffix stemming) were added after seeing misses on this set. High scores "
              "show the pipeline and scorers work on these documents, not that retrieval generalizes.", ""]
    return "\n".join(lines)


def _pct(xs, p):
    xs = sorted(xs)
    return xs[min(len(xs) - 1, int(round(p * (len(xs) - 1))))] if xs else None


def run_real(args, spec, questions, corpus, retrieval_metrics):
    """Capped real-model runs (M3). One Budget covers every repeat and judge call."""
    from src.adp.budget import Budget, BudgetExceeded
    from src.pida import judge as judge_mod, providers

    budget = Budget(args.max_usd)
    if args.provider == "azure-openai":
        provider = providers.AzureOpenAIProvider(model=AZURE_MODEL, budget=budget)
        judge_provider = providers.AzureOpenAIProvider(model=AZURE_MODEL, budget=budget, system=judge_mod.SYSTEM)
    else:
        provider = providers.ClaudeProvider(model=args.model, budget=budget)
        judge_provider = providers.ClaudeProvider(model=args.model, budget=budget, system=judge_mod.SYSTEM)
    tracer = None
    RUNS_DIR.mkdir(exist_ok=True)
    if args.trace:
        from src.pida.tracing import MlflowTracer
        tracer = MlflowTracer(f"sqlite:///{RUNS_DIR / 'mlflow.db'}", experiment=f"pida-{args.provider}",
                              artifact_dir=RUNS_DIR / "mlruns")
    by_id = {q["id"]: q for q in questions}
    runs = []
    for i in range(args.repeats):
        results, rows, m = run_agent(corpus, questions, lambda: provider, tracer=tracer, stop_on=(BudgetExceeded,))
        judged = []
        if args.judge:
            for r in results:
                if r["status"] != "answered":
                    continue
                try:
                    budget.reserve(AZURE_MODEL if args.provider == "azure-openai" else args.model, 4000, 4000)
                except BudgetExceeded:
                    break
                v = judge_mod.judge(r, by_id[r["question_id"]], corpus, judge_provider)
                judged.append({"id": r["question_id"], **v})
        complete = len(results) == len(questions)
        m = {**retrieval_metrics, **m}
        if m.get("restricted_chunks_sent_agent") is not None:
            m["restricted_chunks_sent"] = retrieval_metrics["restricted_chunks_sent"] + m["restricted_chunks_sent_agent"]
        runs.append({"run": i + 1, "complete": complete, "results": results, "rows": rows, "metrics": m,
                     "gates": scorers.gate_table(m) if complete else None, "judged": judged})
        print(f"run {i + 1}: {len(results)}/{len(questions)} questions, spent ${budget.spent_usd:.4f} "
              f"of ${budget.cap_usd:.2f} in {budget.calls} calls")
        if not complete:
            print("budget cap reached; stopping")
            break
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    raw = RUNS_DIR / f"{args.provider}-{stamp}.json"
    raw.write_text(json.dumps({"runs": runs, "usage": provider.usage, "judge_usage": judge_provider.usage},
                              default=str, indent=1))
    print(f"raw results: {raw}")
    return runs, budget, provider, judge_provider


def render_real(args, spec, runs, budget, provider, judge_provider, corpus):
    model = (provider.usage[0]["model"] if provider.usage else AZURE_MODEL) if args.provider == "azure-openai" \
        else args.model
    usage = provider.usage + judge_provider.usage
    secs = [r["seconds"] for run in runs for r in run["results"]]
    lines = [f"# Track 5 evaluation results: {args.provider} ({model})", "",
             f"- Date: {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')}; Python {platform.python_version()}",
             f"- Command: `uv run --group agents python scripts/pida_eval.py --provider {args.provider} "
             f"--max-usd {args.max_usd:g} --repeats {args.repeats}{' --judge' if args.judge else ''}"
             f"{' --trace' if args.trace else ''} --write`",
             f"- Inputs: seed {spec['seed']}, {len(corpus.registry)} documents, {len(corpus.chunks)} chunks, "
             f"{len(runs[0]['rows']) if runs else 0} questions per run",
             f"- Spend: **${budget.spent_usd:.4f}** of a ${budget.cap_usd:.2f} cap in {budget.calls} calls "
             f"({sum(u['input_tokens'] for u in usage):,} input and {sum(u['output_tokens'] for u in usage):,} "
             "output tokens), priced with `src/adp/budget.py`; check the Azure bill for the billed amount.",
             f"- Latency per question: p50 {_pct(secs, .5)} s, p95 {_pct(secs, .95)} s", "",
             "## Code gates per run", "", "| Metric | Gate | " + " | ".join(f"Run {r['run']}" for r in runs) + " |",
             "|---|---|" + "---:|" * len(runs)]
    names = [g[0] for g in scorers.GATES]
    for gi, name in enumerate(names):
        cells = []
        for run in runs:
            if not run["gates"]:
                cells.append("incomplete")
            else:
                row = run["gates"][gi]
                cells.append(f"{row[2]} {'✓' if row[4] == 'pass' else '✗'}")
        gate = scorers.gate_table({})[gi][3]
        lines.append(f"| {name} | {gate} | " + " | ".join(cells) + " |")
    lines += ["", "## Reported (not gated)", ""]
    for run in runs:
        m, j = run["metrics"], run["judged"]
        jc = [x for x in j if "error" not in x]
        judge_txt = (f"judge correct {sum(x['correct'] for x in jc)}/{len(jc)}, grounded "
                     f"{sum(x['grounded'] for x in jc)}/{len(jc)}" + (f", {len(j) - len(jc)} judge errors" if len(jc) < len(j) else "")
                     ) if j else "no judge"
        cost = sum(r["usage"]["cost_usd"] for r in run["results"])
        lines.append(f"- Run {run['run']}: fact coverage {m.get('fact_coverage', 0) or 0:.1%}, proposals "
                     f"{m.get('proposals_ok', '-')}, {judge_txt}, agent cost ${cost:.4f}")
    lines += ["", "## Status per question", "", "| Id | Expected | " + " | ".join(f"Run {r['run']}" for r in runs) + " |",
              "|---|---|" + "---|" * len(runs)]
    ids = [r["id"] for r in runs[0]["rows"]] if runs else []
    for qid in ids:
        exp = next(r["expected"] for r in runs[0]["rows"] if r["id"] == qid)
        cells = []
        for run in runs:
            row = next((r for r in run["rows"] if r["id"] == qid), None)
            if row is None:
                cells.append("-")
            else:
                extra = f" ({', '.join(row['reasons'])})" if row["reasons"] else ""
                cells.append(f"{row['status']}{extra}{'' if row['status_ok'] else ' ✗'}")
        lines.append(f"| {qid} | {exp} | " + " | ".join(cells) + " |")
    disagreements = [(run["run"], x) for run in runs for x in run["judged"]
                     if "error" not in x and not (x["correct"] and x["grounded"])]
    if disagreements:
        lines += ["", "## Judge flags for human review", "", "| Run | Id | Correct | Grounded | Note |",
                  "|---:|---|---|---|---|"]
        lines += [f"| {r} | {x['id']} | {x['correct']} | {x['grounded']} | {x['note']} |" for r, x in disagreements]
    lines += ["", "## Limits", "",
              "Synthetic documents written together with the questions; three runs of one small model. "
              "The judge is the same model as the agent. Code gates decide; judge flags need a person.", ""]
    return "\n".join(lines)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--write", action="store_true", help="write the results markdown under docs/pida/")
    ap.add_argument("--retrieval-only", action="store_true", help="skip the agent (M1 gates only)")
    ap.add_argument("--provider", choices=("fake", "azure-openai", "claude"), default="fake")
    ap.add_argument("--model", help="Claude model id (needs a price in src/adp/budget.py)")
    ap.add_argument("--max-usd", type=float, help="hard spend cap across all repeats (required for real providers)")
    ap.add_argument("--repeats", type=int, default=1)
    ap.add_argument("--judge", action="store_true", help="LLM judges on answered results (reported only)")
    ap.add_argument("--trace", action="store_true", help="MLflow traces in .pida-runs/mlflow.db")
    args = ap.parse_args(argv)
    if args.provider != "fake" and not args.max_usd:
        ap.error("real providers need --max-usd")
    if args.provider == "claude" and not args.model:
        ap.error("--provider claude needs --model")

    spec, questions = load_questions()
    corpus = corpus_mod.build(seed=spec["seed"])
    rows, metrics = run_retrieval(corpus, questions)
    extraction = extract.field_accuracy(corpus.findings, corpus.ground_truth)

    if args.provider != "fake":
        runs, budget, provider, judge_provider = run_real(args, spec, questions, corpus, metrics)
        if args.write:
            out = Path(str(REAL_RESULTS).format(provider=args.provider))
            out.write_text(render_real(args, spec, runs, budget, provider, judge_provider, corpus))
            print(f"wrote {out}")
        bad = [n for run in runs if run["gates"] for n in scorers.failed(run["gates"])]
        return 1 if bad or not all(run["complete"] for run in runs) else 0

    agent_rows = None
    if not args.retrieval_only:
        _, agent_rows, agent_metrics = run_agent(corpus, questions, fakes.KeywordAgent)
        metrics.update(agent_metrics)
        metrics["restricted_chunks_sent"] += agent_metrics["restricted_chunks_sent_agent"]
    gates = scorers.gate_table(metrics)

    width = max(len(r[0]) for r in gates)
    from_fb = sum(1 for q in questions if q.get("from_feedback"))
    print(f"Track 5 offline eval: {len(questions)} questions ({from_fb} from feedback), "
          f"{len(corpus.chunks)} chunks, seed {spec['seed']}")
    for name, kind, value, gate, verdict in gates:
        print(f"  {name:<{width}}  {kind:<4}  {value:>6}  {gate:<8}  {verdict}")
    print(f"  extraction: {extraction['correct']}/{extraction['fields']} fields exact "
          f"({extraction['accuracy']:.1%}), {len(corpus.quarantine)} quarantined")
    for r in rows:
        if r["recall"] is not None and r["recall"] < 1:
            print(f"  miss {r['id']}: retrieved {', '.join(r['retrieved'])}")
    if agent_rows:
        print(f"  reported: fact coverage {metrics['fact_coverage']:.1%}, proposals {metrics['proposals_ok']}")
        for r in agent_rows:
            if not r["status_ok"]:
                print(f"  status {r['id']}: expected {r['expected']}, got {r['status']} ({', '.join(r['reasons'])})")
    if args.write:
        RESULTS.write_text(render(spec, rows, metrics, gates, extraction, corpus, agent_rows))
        print(f"wrote {RESULTS}")
    bad = scorers.failed(gates)
    if bad:
        print("FAILED gates: " + ", ".join(bad))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
