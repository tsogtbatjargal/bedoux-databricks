"""Track 5 local app (M5): ask, see sources, approve or reject proposals, give
feedback, review feedback, and watch operations.

    uv run --group app python -m streamlit run apps/pida_app.py

Synthetic data and the offline KeywordAgent only: no model, no cloud, $0.
Query parameters make states reproducible for screenshots:
?page=ask&role=analyst&ask=3&decide=approved, ?page=operations&demo=1.
"""

import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import streamlit as st

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.pida import agent, corpus as corpus_mod, fakes, feedback, store as store_mod  # noqa: E402

RUNS = ROOT / ".pida-runs"
SAMPLES = [
    "SEG-04 has a corrosion finding. What severity is it and how quickly must the contractor repair it?",
    "Which segments had corrosion findings above the repair threshold last quarter, and what response time does the contract require?",
    "What is the maximum operating pressure of SEG-03 in kPa?",
    "Propose a work order for the SEG-12 corrosion anomaly.",
    "What did the security assessment find at the Kingfisher valve station?",
    "What did the crew note say about the SEG-08 launcher barrel?",
]
STATUS_STYLE = {"answered": ("green", "Answered"), "declined": ("gray", "Declined"),
                "needs_human_review": ("orange", "Sent to human review"),
                "rejected_citation": ("red", "Rejected: bad citation"), "provider_error": ("red", "Provider error")}

st.set_page_config(page_title="PIDA: pipeline inspection document assistant", page_icon="🛢️", layout="wide")


params = st.query_params


@st.cache_resource
def load(db_name):
    RUNS.mkdir(exist_ok=True)
    c = corpus_mod.build(RUNS / "docs")
    return c, store_mod.Store(RUNS / db_name)


# Demo data goes to its own database so it never mixes with real use.
corpus, store = load("app-demo.db" if params.get("demo") == "1" else "app.db")


def ask(question, role):
    r = agent.answer(question, role, corpus, fakes.KeywordAgent())
    aid = store.record_answer(r)
    st.session_state["last"] = (aid, r)
    return aid, r


def seed_demo():
    """Fill an empty store with the golden questions spread over a week (demo data, offline fake)."""
    if store.rows("answers"):
        return
    import yaml

    qs = yaml.safe_load((ROOT / "config/pida/eval/questions.yml").read_text())["questions"]
    start = datetime(2026, 12, 24, 8, tzinfo=timezone.utc)
    for i, q in enumerate(qs * 2):
        r = agent.answer(q["question"], q.get("role", "analyst"), corpus, fakes.KeywordAgent())
        aid = store.record_answer(r, asked_at=(start + timedelta(hours=3 * i)).isoformat(timespec="seconds"))
        if i % 4 == 0:
            store.add_feedback(aid, "up")
        if q["id"] in ("q04", "q12") and i < len(qs):
            store.add_feedback(aid, "down", "Lists other contracts too; I only asked about one." if q["id"] == "q04"
                               else "Does not say the wall loss or anomaly type.")


with st.sidebar:
    st.title("PIDA")
    st.caption("Pipeline Inspection Document Assistant. Track 5 of bedoux-databricks.")
    pages = ["Ask", "Review feedback", "Operations"]
    page = st.radio("Page", pages, index=pages.index({"ask": "Ask", "review": "Review feedback",
                                                       "operations": "Operations"}.get(params.get("page", "ask"), "Ask")))
    roles = ["analyst", "integrity_lead"]
    role = st.selectbox("Your role", roles, index=roles.index(params.get("role", "analyst")))
    st.info("All documents are synthetic (a fictional pipeline operator). The model here is an offline "
            "keyword fake with no understanding; it exercises the guardrails, not answer quality.")
    if params.get("demo") == "1":
        seed_demo()


def render_answer(aid, r):
    color, label = STATUS_STYLE[r["status"]]
    st.markdown(f"**Status:** :{color}[{label}]" + (f" · reasons: `{', '.join(r['reasons'])}`" if r["reasons"] else ""))
    if r["answer"]:
        st.write(r["answer"])
    elif r["status"] == "declined":
        st.write("The documents you can see don't answer this.")
    elif r["status"] == "needs_human_review":
        st.write("A source document contains text that looks like an instruction to the model. "
                 "A person reviews this question; no answer is shown.")
    if r["citations"]:
        with st.expander(f"Sources ({len(r['citations'])})", expanded=True):
            by_id = {c.chunk_id: c for c in corpus.chunks}
            for cid in r["citations"]:
                if cid in by_id:
                    c = by_id[cid]
                    st.markdown(f"`{cid}` · {c.doc_type.replace('_', ' ')} · section *{c.section}*")
                    st.caption(c.text.split('] ', 1)[-1])
                elif cid.startswith("finding:"):
                    f = next(x for x in corpus.findings if f"finding:{x['doc_id']}" == cid)
                    st.markdown(f"`{cid}` · extracted finding: {f['segment']}, {f['anomaly_type']}, "
                                f"{f['max_wall_loss_pct']}% wall loss, severity **{f['severity']}** (rules)")
                elif cid.startswith("terms:"):
                    t = next(x for x in corpus.contracts if f"terms:{x['doc_id']}" == cid)
                    st.markdown(f"`{cid}` · {t['contractor']}: immediate {t['response_time']['immediate']}, "
                                f"scheduled {t['response_time']['scheduled']}")
                else:
                    st.markdown(f"`{cid}` · work-order proposal")
    p = r.get("proposal")
    if p and p["status"] == "awaiting_approval":
        st.subheader("Proposed work order")
        decided = store.decision_for(p["proposal_id"])
        st.markdown(f"**{p['proposal_id']}** · segment **{p['segment']}** · reason: {p['reason']} · "
                    f"evidence: {', '.join(p['citations'])}")
        if decided:
            st.success(f"{decided['decision'].capitalize()} by {decided['decided_by']} at {decided['decided_at']}. "
                       "Nothing was applied by the assistant.")
        else:
            st.warning("Awaiting approval. The assistant cannot approve its own proposal.")
            who = st.text_input("Decided by", value=params.get("by", ""), key=f"by-{aid}")
            c1, c2 = st.columns(2)
            auto = params.get("decide")
            if c1.button("Approve", key=f"ap-{aid}", disabled=not who) or (auto == "approved" and who):
                store.decide(aid, "approved", who)
                st.rerun()
            if c2.button("Reject", key=f"rj-{aid}", disabled=not who) or (auto == "rejected" and who):
                store.decide(aid, "rejected", who)
                st.rerun()
    st.divider()
    st.caption("Was this useful?")
    c1, c2 = st.columns([1, 5])
    if c1.button("👍", key=f"up-{aid}"):
        store.add_feedback(aid, "up")
        st.toast("Thanks")
    with c2.popover("👎 Not useful"):
        reason = st.text_input("What was wrong?", key=f"why-{aid}")
        if st.button("Send", key=f"down-{aid}", disabled=not reason.strip()):
            store.add_feedback(aid, "down", reason)
            st.toast("Recorded for review")


if page == "Ask":
    st.header("Ask the inspection documents")
    preset = params.get("ask")
    pick = st.selectbox("Sample questions", ["(type your own)"] + SAMPLES,
                        index=(int(preset) + 1) if preset is not None else 0)
    q = st.text_input("Question", value="" if pick.startswith("(") else pick)
    if st.button("Ask", type="primary", disabled=not q.strip()):
        ask(q, role)
    elif preset is not None and "last" not in st.session_state:
        ask(SAMPLES[int(preset)], role)
    if "last" in st.session_state:
        render_answer(*st.session_state["last"])

elif page == "Review feedback":
    st.header("Review thumbs-down feedback")
    st.caption("A person decides what the right result was. Promoted cases join the evaluation set "
               "(config/pida/eval/feedback_cases.yml), so the gates cover them from then on.")
    pending = store.pending_feedback()
    if not pending:
        st.write("Nothing to review.")
    for fb in pending:
        with st.container(border=True):
            st.markdown(f"**{fb['question']}** · role `{fb['role']}` · status `{fb['status']}`")
            st.caption(fb["answer"] or "(no answer shown)")
            st.markdown(f"Reason: *{fb['reason']}*")
            c1, c2, c3 = st.columns([2, 3, 2])
            exp = c1.selectbox("Expected status", feedback.STATUSES, key=f"exp-{fb['feedback_id']}")
            srcs = c2.text_input("Expected sources (doc ids, comma-separated)", key=f"src-{fb['feedback_id']}")
            who = c3.text_input("Reviewer", key=f"rev-{fb['feedback_id']}")
            b1, b2 = st.columns(2)
            if b1.button("Promote to eval case", key=f"pr-{fb['feedback_id']}", disabled=not who.strip()):
                cid = feedback.promote(fb, exp, [s.strip() for s in srcs.split(",") if s.strip()], who)
                store.mark_reviewed(fb["feedback_id"], cid)
                st.rerun()
            if b2.button("Dismiss", key=f"dm-{fb['feedback_id']}"):
                store.mark_reviewed(fb["feedback_id"])
                st.rerun()

else:
    st.header("Operations")
    ops = store_mod.operations(store)
    if not ops["questions"]:
        st.write("No questions yet. Open with ?page=operations&demo=1 to load demo data.")
    else:
        share = ops["share"]
        cols = st.columns(4)
        cols[0].metric("Questions", ops["questions"])
        cols[1].metric("Answered", f"{share.get('answered', 0):.0%}")
        cols[2].metric("Declined", f"{share.get('declined', 0):.0%}")
        cols[3].metric("Sent to review", f"{share.get('needs_human_review', 0):.0%}")
        cols = st.columns(4)
        cols[0].metric("Citation rejections", ops["citation_rejections"])
        tdr = ops["thumbs_down_rate"]
        cols[1].metric("Thumbs-down rate", "-" if tdr is None else f"{tdr:.0%}")
        cols[2].metric("Cost per answer", f"${ops['cost_per_answer']:.4f}")
        cols[3].metric("Latency p50 / p95", f"{ops['p50_s']:.2f} / {ops['p95_s']:.2f} s")
        c1, c2 = st.columns(2)
        c1.subheader("Questions per day")
        c1.bar_chart(ops["per_day"])
        c2.subheader("Outcome")
        c2.bar_chart(ops["by_status"], horizontal=True)
        st.caption(f"Illustrative estimate, not a measurement: {ops['hours_returned_estimate']:.1f} hours returned = "
                   f"answered questions × {ops['minutes_saved_assumption']} minutes assumed saved per answer. "
                   "Cost is $0 because this app uses the offline fake; the capped real-model runs are in "
                   "docs/pida/evaluation-results-azure-openai.md.")
