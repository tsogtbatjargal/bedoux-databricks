"""Track 5 M3 plumbing without a network call: the real-provider path of
scripts/pida_eval.py with a stub OpenAI client (the KeywordAgent answers,
the judge always agrees), the budget, MLflow tracing and the report.
Skipped when the optional agents group (openai, mlflow) is not installed.
"""

import importlib.util
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

pytest.importorskip("openai")

from src.pida import fakes, judge as judge_mod, providers  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]


class StubClient:
    def __init__(self, model="gpt-5.4-mini-2026-03-17"):
        self.model = model
        self.agent = fakes.KeywordAgent()
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self._create))

    def with_options(self, **_):
        return self

    def _create(self, model, messages, **_):
        system, user = messages[0]["content"], messages[1]["content"]
        if system == judge_mod.SYSTEM:
            content = json.dumps({"correct": True, "grounded": True, "note": "stub"})
        else:
            content = self.agent.complete(user, timeout_s=1)
        msg = SimpleNamespace(content=content, refusal=None)
        return SimpleNamespace(model=self.model, id="stub", choices=[SimpleNamespace(message=msg, finish_reason="stop")],
                               usage=SimpleNamespace(prompt_tokens=len(system + user) // 4, completion_tokens=200))


@pytest.fixture
def eval_mod(monkeypatch, tmp_path):
    monkeypatch.setenv("AZURE_OPENAI_API_KEY", "stub")
    monkeypatch.setenv("AZURE_OPENAI_ENDPOINT", "https://stub.invalid")
    real_init = providers.AzureOpenAIProvider.__init__

    def init(self, *a, **kw):
        kw["client"] = StubClient()
        real_init(self, *a, **kw)

    monkeypatch.setattr(providers.AzureOpenAIProvider, "__init__", init)
    spec = importlib.util.spec_from_file_location("pida_eval", ROOT / "scripts/pida_eval.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    monkeypatch.setattr(mod, "RUNS_DIR", tmp_path / "runs")
    monkeypatch.setattr(mod, "REAL_RESULTS", tmp_path / "results-{provider}.md")
    return mod


def test_real_path_end_to_end_with_stub(eval_mod, tmp_path):
    rc = eval_mod.main(["--provider", "azure-openai", "--max-usd", "3", "--repeats", "2", "--judge", "--write"])
    assert rc == 0
    report = (tmp_path / "results-azure-openai.md").read_text()
    assert "Run 1" in report and "Run 2" in report and "of a $3.00 cap" in report
    raw = json.loads(next((tmp_path / "runs").glob("azure-openai-*.json")).read_text())
    assert len(raw["runs"]) == 2 and raw["runs"][0]["judged"]


def test_budget_cap_stops_the_run(eval_mod, tmp_path):
    rc = eval_mod.main(["--provider", "azure-openai", "--max-usd", "0.05", "--repeats", "3", "--write"])
    assert rc == 1  # incomplete run
    raw = json.loads(next((tmp_path / "runs").glob("azure-openai-*.json")).read_text())
    assert len(raw["runs"]) == 1 and not raw["runs"][0]["complete"]
    spent = sum(u["cost_usd"] for u in raw["usage"])
    assert spent <= 0.05


def test_unexpected_model_is_an_error(monkeypatch):
    monkeypatch.setenv("AZURE_OPENAI_API_KEY", "stub")
    monkeypatch.setenv("AZURE_OPENAI_ENDPOINT", "https://stub.invalid")
    p = providers.AzureOpenAIProvider(client=StubClient(model="gpt-5.4-2026-03-05"))
    with pytest.raises(ValueError):
        p.complete(json.dumps({"question": "x", "tool_results": []}), timeout_s=1)


def test_mlflow_trace_records_spans(tmp_path):
    pytest.importorskip("mlflow")
    import mlflow

    from src.pida import agent, corpus
    from src.pida.tracing import MlflowTracer

    tracer = MlflowTracer(f"sqlite:///{tmp_path / 'mlflow.db'}", experiment="pida-test",
                          artifact_dir=tmp_path / "mlruns")
    c = corpus.build(tmp_path / "docs")
    r = agent.answer("Propose a work order for the SEG-12 corrosion anomaly.", "analyst", c, fakes.KeywordAgent(),
                     tracer=tracer)
    assert r["trace_id"]
    tracer.flush()
    trace = mlflow.get_trace(r["trace_id"])
    names = [s.name for s in trace.data.spans]
    assert names[0] == "pida.answer" and "tool.propose_work_order" in names and "model_call" in names
