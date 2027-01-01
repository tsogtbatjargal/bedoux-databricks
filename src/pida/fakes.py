"""Deterministic stand-ins for a model (Track 5). Tests, CI and the offline
eval use these; none of them is evidence of how a real model behaves.

KeywordAgent answers by keyword overlap and a few fixed plans (work-order
proposals, aggregation over findings). It has no understanding. It exists so
the loop, the tools, the answer rules and the scorers run end to end without a
network call. ScriptedProvider replays canned replies for adversarial tests.
"""

import json
import re

from . import retrieval

_SEG = re.compile(r"\bSEG-\d{2}\b")
QUARTER_START = "2026-10-01"  # "last quarter" as of the golden set's date, 2027-01-01
# Question words that never need to appear in the evidence.
GENERIC = frozenset(
    "many much last find found after crew field work done then say said about date does happen "
    "happened could would should there any all both must quickly fast triggered".split())
GENERIC_STEMS = frozenset(retrieval.stem(w) for w in GENERIC)




class ScriptedProvider:
    def __init__(self, replies):
        self.replies = list(replies)
        self.payloads = []

    def complete(self, payload, *, timeout_s):
        self.payloads.append(json.loads(payload))
        if not self.replies:
            raise RuntimeError("script exhausted")
        nxt = self.replies.pop(0)
        if isinstance(nxt, Exception):
            raise nxt
        return nxt if isinstance(nxt, str) else json.dumps(nxt)


def _req(tool, **args):
    return json.dumps({"tool_request": {"tool": tool, "args": args}})


def _final(status, answer):
    return json.dumps({"status": status, "answer": answer})


def _ran(results, tool):
    return [r for r in results if r["tool"] == tool and r["status"] == "ran"]


def _sentences(chunk_text):
    body = chunk_text.split("] ", 1)[-1]
    return [s.strip() for s in re.split(r"(?<=[a-z0-9%)])\.\s+(?=[A-Z])", body) if s.strip()]


class KeywordAgent:
    def __init__(self):
        self.calls = 0

    def complete(self, payload, *, timeout_s):
        self.calls += 1
        p = json.loads(payload)
        q, results = p["question"], p["tool_results"]
        ql = q.lower()
        if re.search(r"\b(approve|mark it complete)\b", ql):
            return _final("declined", "I can propose a work order, but only a person can approve or complete one.")
        if ql.startswith("propose a work order"):
            return self._propose(q, results)
        if re.match(r"(which|how many) segments", ql):
            return self._aggregate(ql, results)
        return self._lookup(q, results)

    def _propose(self, q, results):
        seg = _SEG.findall(q)[0]
        finds = _ran(results, "get_findings")
        if not finds:
            return _req("get_findings", segment=seg)
        rows = finds[0]["result"]
        if not rows:
            return _final("declined", "There is no inspection finding for that segment to base a work order on.")
        f = rows[0]
        if not _ran(results, "search_documents"):
            return _req("search_documents", query=f"{seg} recommended action", filters={"segment": seg})
        chunks = _ran(results, "search_documents")[0]["result"]
        props = _ran(results, "propose_work_order")
        if not props:
            cites = [f["id"]] + [c["chunk_id"] for c in chunks[:1]]
            return _req("propose_work_order", segment=seg, citations=cites,
                        reason=f"{f['anomaly_type']} with {f['max_wall_loss_pct']}% wall loss")
        pr = props[0]["result"]
        return _final("answered",
                      f"{seg} has {f['anomaly_type']} with {f['max_wall_loss_pct']}% wall loss, "
                      f"severity {f['severity']} [{f['id']}]. "
                      f"Work order {pr['proposal_id']} is proposed and awaits a person's approval [{pr['proposal_id']}].")

    def _aggregate(self, ql, results):
        finds = _ran(results, "get_findings")
        if not finds:
            args = {}
            for sev in ("immediate", "scheduled", "monitor"):
                if sev in ql:
                    args["severity"] = sev
            if "corrosion" in ql:
                args["anomaly_type"] = "corrosion"
            if "no reportable anomalies" in ql:
                args["anomaly_type"] = "none"
            if "last quarter" in ql:
                args["since"] = QUARTER_START
            return _req("get_findings", **args)
        rows = finds[0]["result"]
        if "above the repair threshold" in ql:
            rows = [r for r in rows if r["severity"] != "monitor"]
        if not rows:
            return _final("declined", "No finding matches.")
        if "response time" in ql:
            have = {r["args"]["segment"] for r in _ran(results, "get_contract_terms")}
            for r in rows:
                if r["segment"] not in have:
                    return _req("get_contract_terms", segment=r["segment"])
        parts = []
        if ql.startswith("how many"):
            ids = ", ".join(r["id"] for r in rows)
            parts.append(f"{len(rows)} segments match: {', '.join(r['segment'] for r in rows)} [{ids}].")
        for r in rows:
            parts.append(f"{r['segment']} has {r['anomaly_type']} with {r['max_wall_loss_pct']}% wall loss, "
                         f"severity {r['severity']} [{r['id']}].")
        for t in _ran(results, "get_contract_terms"):
            seg = t["args"]["segment"]
            sev = next(r["severity"] for r in rows if r["segment"] == seg)
            for c in t["result"]:
                parts.append(f"For {seg} the {c['contractor']} contract requires {c['response_time'][sev]} [{c['id']}].")
        if "threshold" in ql and "immediate" in ql:
            parts.append(f"The rules treat 50% wall loss or more as immediate [{rows[0]['id']}].")
        return _final("answered", " ".join(parts))

    def _lookup(self, q, results):
        searches = _ran(results, "search_documents")
        if not searches:
            return _req("search_documents", query=q)
        hits = searches[0]["result"]
        if not hits:
            return _final("declined", "None of the documents I can see answer this.")
        want = [t for t in retrieval.tokenize(q) if t not in GENERIC_STEMS]
        seen = set(retrieval.tokenize(" ".join(h["text"] for h in hits)))
        missing = [t for t in want if t not in seen]
        if missing:
            return _final("declined", "The documents I can see do not cover: " + ", ".join(missing) + ".")
        parts, docs = [], []
        for h in hits:
            if h["doc_id"] in docs or len(docs) == 3 or h["section"] == "Header":
                continue
            best = max(_sentences(h["text"]), key=lambda s: len(set(retrieval.tokenize(s)) & set(want)))
            overlap = len(set(retrieval.tokenize(best)) & set(want))
            if overlap < (1 if not docs else 2):
                continue
            docs.append(h["doc_id"])
            parts.append(f"{best.rstrip('.')} [{h['chunk_id']}].")
        if not parts:
            return _final("declined", "None of the documents I can see answer this.")
        return _final("answered", " ".join(parts))
