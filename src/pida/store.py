"""Local SQLite store for the Track 5 app (M5).

Mirrors the contract's append-only tables: answers, approvals (a person's
decision on a proposal) and feedback. The agent never writes here; the app
does, after the agent returns. On Databricks these would be the Delta tables
pida.answers, pida.approvals and pida.feedback (designed, not deployed).
"""

import json
import sqlite3
import uuid
from datetime import datetime, timezone

SCHEMA = """
create table if not exists answers (
  answer_id text primary key, asked_at text, question text, role text, status text,
  reasons text, answer text, citations text, proposal text, seconds real, cost_usd real,
  provider text, trace_id text);
create table if not exists approvals (
  proposal_id text, answer_id text, segment text, decision text check (decision in ('approved','rejected')),
  decided_by text, decided_at text, note text);
create table if not exists feedback (
  feedback_id text primary key, answer_id text, rating text check (rating in ('up','down')),
  reason text, created_at text, reviewed integer default 0, eval_case_id text);
"""


def _now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class Store:
    def __init__(self, path):
        self.db = sqlite3.connect(str(path), check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.db.executescript(SCHEMA)

    def record_answer(self, result, provider="keyword-fake", cost_usd=0.0, asked_at=None):
        aid = f"ans-{uuid.uuid4().hex[:10]}"
        self.db.execute(
            "insert into answers values (?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (aid, asked_at or _now(), result["question"], result["role"], result["status"],
             json.dumps(result["reasons"]), result["answer"], json.dumps(result["citations"]),
             json.dumps(result["proposal"]) if result.get("proposal") else None, result["seconds"], cost_usd,
             provider, result.get("trace_id")))
        self.db.commit()
        return aid

    def decide(self, answer_id, decision, decided_by, note=""):
        """A person's decision on the answer's awaiting proposal. One decision per proposal."""
        row = self.db.execute("select proposal from answers where answer_id=?", (answer_id,)).fetchone()
        if row is None or not row["proposal"]:
            raise ValueError("no proposal on this answer")
        p = json.loads(row["proposal"])
        if p.get("status") != "awaiting_approval":
            raise ValueError(f"proposal is {p.get('status')}")
        if not decided_by:
            raise ValueError("a decision needs a person")
        if self.decision_for(p["proposal_id"]):
            raise ValueError("already decided")
        self.db.execute("insert into approvals values (?,?,?,?,?,?,?)",
                        (p["proposal_id"], answer_id, p["segment"], decision, decided_by, _now(), note))
        self.db.commit()

    def decision_for(self, proposal_id):
        row = self.db.execute("select * from approvals where proposal_id=?", (proposal_id,)).fetchone()
        return dict(row) if row else None

    def add_feedback(self, answer_id, rating, reason=""):
        if rating == "down" and not reason.strip():
            raise ValueError("a thumbs-down needs a reason")
        fid = f"fb-{uuid.uuid4().hex[:10]}"
        self.db.execute("insert into feedback (feedback_id, answer_id, rating, reason, created_at) values (?,?,?,?,?)",
                        (fid, answer_id, rating, reason.strip(), _now()))
        self.db.commit()
        return fid

    def mark_reviewed(self, feedback_id, eval_case_id=None):
        self.db.execute("update feedback set reviewed=1, eval_case_id=? where feedback_id=?", (eval_case_id, feedback_id))
        self.db.commit()

    def rows(self, table):
        return [dict(r) for r in self.db.execute(f"select * from {table}")]  # noqa: S608 - fixed names only

    def pending_feedback(self):
        q = ("select f.*, a.question, a.role, a.status, a.answer from feedback f join answers a using (answer_id) "
             "where f.rating='down' and f.reviewed=0 order by f.created_at")
        return [dict(r) for r in self.db.execute(q)]


def operations(store, minutes_saved_per_answer=10):
    """Operations metrics from the answers and feedback tables."""
    answers, feedback = store.rows("answers"), store.rows("feedback")
    n = len(answers)
    by_status, per_day = {}, {}
    for a in answers:
        by_status[a["status"]] = by_status.get(a["status"], 0) + 1
        per_day[a["asked_at"][:10]] = per_day.get(a["asked_at"][:10], 0) + 1
    secs = sorted(a["seconds"] for a in answers)
    pct = (lambda p: secs[min(len(secs) - 1, int(round(p * (len(secs) - 1))))] if secs else None)
    downs = sum(f["rating"] == "down" for f in feedback)
    answered = by_status.get("answered", 0)
    return {
        "questions": n, "per_day": dict(sorted(per_day.items())), "by_status": by_status,
        "share": {k: v / n for k, v in by_status.items()} if n else {},
        "citation_rejections": by_status.get("rejected_citation", 0),
        "feedback": len(feedback), "thumbs_down_rate": downs / len(feedback) if feedback else None,
        "cost_per_answer": (sum(a["cost_usd"] or 0 for a in answers) / n) if n else None,
        "p50_s": pct(.5), "p95_s": pct(.95),
        "hours_returned_estimate": answered * minutes_saved_per_answer / 60,
        "minutes_saved_assumption": minutes_saved_per_answer,
    }
