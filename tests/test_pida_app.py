"""Track 5 M5: the app's store (answers, approvals, feedback), feedback
promotion and operations metrics. The Streamlit page test is skipped when
the optional app group is not installed.
"""

import pytest
import yaml

from src.pida import agent, corpus, fakes, feedback, store as store_mod


@pytest.fixture(scope="module")
def c(tmp_path_factory):
    return corpus.build(tmp_path_factory.mktemp("pida-app"))


@pytest.fixture
def s(tmp_path):
    return store_mod.Store(tmp_path / "app.db")


def _ask(c, s, q, role="analyst"):
    r = agent.answer(q, role, c, fakes.KeywordAgent())
    return s.record_answer(r), r


def test_decision_needs_a_person_and_happens_once(c, s):
    aid, r = _ask(c, s, "Propose a work order for the SEG-12 corrosion anomaly.")
    with pytest.raises(ValueError):
        s.decide(aid, "approved", "")
    s.decide(aid, "approved", "Reviewer A")
    assert s.decision_for(r["proposal"]["proposal_id"])["decided_by"] == "Reviewer A"
    with pytest.raises(ValueError):
        s.decide(aid, "rejected", "Reviewer B")
    plain, _ = _ask(c, s, "When was SEG-09 last inspected?")
    with pytest.raises(ValueError):
        s.decide(plain, "approved", "Reviewer A")


def test_feedback_and_promotion(c, s, tmp_path):
    aid, _ = _ask(c, s, "When does the Prairie Pipe Repair Ltd. contract expire?")
    with pytest.raises(ValueError):
        s.add_feedback(aid, "down", "  ")
    fid = s.add_feedback(aid, "down", "Lists other contracts too")
    pending = s.pending_feedback()
    assert [p["feedback_id"] for p in pending] == [fid]
    path = tmp_path / "cases.yml"
    path.write_text("# header kept\ncases: []\n")
    with pytest.raises(ValueError):
        feedback.promote(pending[0], "answered", reviewer="")
    case_id = feedback.promote(pending[0], "answered", ["MC-02"], reviewer="Reviewer A", path=path)
    s.mark_reviewed(fid, case_id)
    assert s.pending_feedback() == []
    text = path.read_text()
    assert text.startswith("# header kept")
    case = yaml.safe_load(text)["cases"][0]
    assert case["id"] == "fb01" and case["expected_sources"] == ["MC-02"] and case["from_feedback"] == fid
    assert feedback.load(path)[0]["question"].startswith("When does")


def test_operations_metrics(c, s):
    for q in ["When was SEG-09 last inspected?", "What is the maximum operating pressure of SEG-03 in kPa?",
              "What did the crew note say about the SEG-08 launcher barrel?"]:
        aid, _ = _ask(c, s, q)
    s.add_feedback(aid, "down", "no answer")
    ops = store_mod.operations(s, minutes_saved_per_answer=12)
    assert ops["questions"] == 3
    assert ops["by_status"] == {"answered": 1, "declined": 1, "needs_human_review": 1}
    assert ops["thumbs_down_rate"] == 1.0 and ops["hours_returned_estimate"] == pytest.approx(0.2)


def test_committed_feedback_cases_are_valid():
    for case in feedback.load():
        assert case["expected_status"] in feedback.STATUSES and case["reviewed_by"]


def test_app_pages_render():
    pytest.importorskip("streamlit")
    from streamlit.testing.v1 import AppTest

    from pathlib import Path

    app = Path(__file__).resolve().parents[1] / "apps" / "pida_app.py"
    at = AppTest.from_file(str(app), default_timeout=120)
    at.query_params["ask"] = "3"
    at.run()
    assert not at.exception
    assert any("Awaiting approval" in w.value for w in at.warning)
