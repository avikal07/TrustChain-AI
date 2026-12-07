"""Machine-readable decision trace with a SHA-256 hash chain (tamper-evident audit log)."""
import hashlib, json
from datetime import datetime, timezone
from . import db, graph, engine, config

GENESIS = "0" * 64


def canon(o):
    return json.dumps(o, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def compute_hash(trace):
    body = {k: v for k, v in trace.items() if k != "hash"}
    return hashlib.sha256(canon(body).encode()).hexdigest()


def build_trace(decision_id, case, evidence, r, K, prev_hash, rnd):
    used = sorted({i for x in r["resolved"].values() for i in x["evidence"]}, key=lambda s: int(s[1:]))
    trust = K["trust"]
    trace = {
        "decision_id": decision_id, "case_id": case["case_id"], "round": rnd,
        "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "request": {"requested_amount": case["requested_amount"], "tenure_months": case["tenure_months"]},
        "decision": r["decision"], "proposed_decision": r["proposed"], "policy_mandated": r["mandated"],
        "escalation_reason": r["escalation_reason"],
        "evidence": [{**e, "used": e["id"] in used, "reliability": round(graph.trust_of(trust, e["source"]), 4)}
                     for e in evidence],
        "evidence_used": used,
        "provenance": {e["id"]: {"source": e["source"], "source_type": e["source_type"],
                                 "reliability": round(graph.trust_of(trust, e["source"]), 4),
                                 "hash": e["hash"][:16]} for e in evidence},
        "resolved_values": {f: x["value"] for f, x in r["resolved"].items()},
        "reasoning_path": engine.reasoning_path(r, evidence, trust),
        "conflicts": r["conflicts"], "missing_info": r["gaps"]["missing"],
        "uncorroborated": r["gaps"]["uncorroborated"],
        "policy_constraints": [{"rule": x["id"], "name": x["name"], "status": x["status"], "detail": x["detail"],
                                "margin": x["margin"]} for x in r["rules"]],
        "model": {"p_default": r["p_default"], "features": r["features"], "contributions": r["feature_contrib"]},
        "confidence_factors": r["factors"], "raw_confidence": r["raw_confidence"],
        "uncertainty": r["uncertainty"], "confidence": r["confidence"], "calibrated": r["calibrated"],
        "knowledge_snapshot": {"trust": {k: round(v, 4) for k, v in trust.items()},
                               "conflict_weight": K["params"]["conflict_weight"],
                               "missing_bump": K["params"]["missing_bump"],
                               "rule_buffer": K["params"]["rule_buffer"],
                               "calibrator_samples": (K["calibrator"] or {}).get("n", 0)},
        "prev_hash": prev_hash,
    }
    trace["hash"] = compute_hash(trace)
    return trace


def last_hash():
    r = db.q("SELECT hash FROM decisions ORDER BY seq DESC LIMIT 1")
    return r[0]["hash"] if r else GENESIS


def verify_chain(tamper_id=None):
    """Walk the chain. If tamper_id is given, mutate an in-memory copy of that record to demonstrate detection."""
    rows = db.q("SELECT id, trace_json FROM decisions ORDER BY seq")
    prev, checked = GENESIS, 0
    for r in rows:
        t = r["trace_json"]
        if tamper_id and r["id"] == tamper_id:
            t = json.loads(json.dumps(t))
            t["confidence"] = round(min(0.99, t["confidence"] + 0.2), 4)
            if t["decision"] != "APPROVE":
                t["decision"] = "APPROVE"
        if t["prev_hash"] != prev:
            return {"valid": False, "checked": checked, "broken_at": r["id"], "reason": "prev_hash does not match the previous record"}
        if compute_hash(t) != t["hash"]:
            return {"valid": False, "checked": checked, "broken_at": r["id"], "reason": "record content does not match its hash"}
        prev, checked = t["hash"], checked + 1
    return {"valid": True, "checked": checked, "head": prev}
