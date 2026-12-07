"""TrustChain AI - FastAPI service."""
import json
from datetime import datetime, timezone
from typing import Dict, Optional
import numpy as np
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from . import config, db, state, engine, audit, graph, feedback, llm, synth, evidence, model as model_mod

app = FastAPI(title="TrustChain AI", version="1.0")
app.mount("/static", StaticFiles(directory=str(config.BASE / "static")), name="static")


@app.on_event("startup")
def _startup():
    model_mod.load()
    state.init_state()


# ------------------------------------------------------------------ core service
def record_decision(case, hidden=None, planted=None, rerun_of=None, use_llm=False, K=None):
    with db.LOCK:
        K = K or state.knowledge()
        r, ev = engine.decide_case(case, K, use_llm)
        seq = (db.q("SELECT COALESCE(MAX(seq),0) m FROM decisions")[0]["m"]) + 1
        did, rnd = f"D-{seq:05d}", db.get_param("round", 0)
        trace = audit.build_trace(did, case, ev, r, K, audit.last_hash(), rnd)
        G = graph.build_graph(ev, r["resolved"], r["conflicts"], r["rules"], r["decision"], K["trust"], did)
        db.x("""INSERT INTO decisions(id,created_at,round,case_json,hidden_json,planted_json,trace_json,graph_json,
                decision,proposed,mandated,confidence,raw_conf,prev_hash,hash,rerun_of)
                VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
             (did, trace["created_at"], rnd, json.dumps(case), json.dumps(hidden) if hidden else None,
              json.dumps(planted) if planted else None, audit.canon(trace), json.dumps(graph.graph_to_json(G)),
              r["decision"], r["proposed"], int(r["mandated"]), r["confidence"], r["raw_confidence"],
              trace["prev_hash"], trace["hash"], rerun_of))
        return did, trace


def summarize(row):
    tr = row["trace_json"]
    return {"id": row["id"], "case_id": tr["case_id"], "applicant": row["case_json"]["applicant"],
            "amount": row["case_json"]["requested_amount"], "round": row["round"], "decision": row["decision"],
            "proposed": row["proposed"], "confidence": row["confidence"], "mandated": bool(row["mandated"]),
            "n_conflicts": len(tr["conflicts"]), "n_missing": len(tr["missing_info"]),
            "outcome": row["outcome"], "correct": row["correct"], "rerun_of": row["rerun_of"],
            "cause": (row["attribution_json"] or {}).get("cause_label"), "created_at": row["created_at"]}


def simulate(n):
    rnd = db.get_param("round", 0)
    counter = db.get_param("counter", 0)
    rng = np.random.default_rng(1000 * (rnd + 1) + 17)
    ids = []
    for i in range(n):
        case, hidden, planted = synth.generate_case(rng, counter + i + 1)
        case["submitted_at"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
        ids.append(record_decision(case, hidden, planted)[0])
    db.set_param("counter", counter + n)
    return ids


# ------------------------------------------------------------------ requests
class SimReq(BaseModel):
    n: int = 150


class DemoReq(BaseModel):
    rounds: int = 3
    n: int = 200


class CaseReq(BaseModel):
    applicant: str = "Applicant"
    requested_amount: float
    tenure_months: int = 36
    sources: Dict[str, Dict[str, object]] = {}
    use_llm: bool = False


class OutcomeReq(BaseModel):
    outcome: str
    verified: Optional[Dict[str, object]] = None


class ExtractReq(BaseModel):
    text: str
    use_llm: bool = True


# ------------------------------------------------------------------ routes
@app.get("/")
def index():
    return FileResponse(config.BASE / "static" / "index.html")


@app.get("/api/status")
def api_status():
    st = llm.status(force=True)
    v = audit.verify_chain()
    return {"ollama": st, "round": db.get_param("round", 0), "chain": v,
            "decisions": db.q("SELECT COUNT(*) c FROM decisions")[0]["c"],
            "thresholds": {"approve_p": config.THRESH_APPROVE_P, "escalate_below": config.ESCALATE_BELOW},
            "calibrated": bool(db.get_param("calibrator"))}


@app.post("/api/simulate")
def api_simulate(req: SimReq):
    ids = simulate(max(1, min(req.n, 1000)))
    return {"created": len(ids), "round": db.get_param("round", 0)}


@app.post("/api/fast-forward")
def api_ff():
    return feedback.fast_forward()


@app.post("/api/demo")
def api_demo(req: DemoReq):
    state.init_state(reset=True)
    for _ in range(max(1, min(req.rounds, 6))):
        simulate(req.n)
        feedback.fast_forward()
    return {"ok": True, "metrics": feedback.metrics()}


@app.post("/api/reset")
def api_reset():
    state.init_state(reset=True)
    return {"ok": True}


@app.get("/api/metrics")
def api_metrics():
    return feedback.metrics()


@app.get("/api/decisions")
def api_decisions(round: Optional[int] = None, decision: Optional[str] = None, outcome: Optional[str] = None,
                  limit: int = 300, offset: int = 0):
    where, args = [], []
    if round is not None: where.append("round=?"); args.append(round)
    if decision: where.append("decision=?"); args.append(decision)
    if outcome == "failed": where.append("correct=0 AND decision!='ESCALATE'")
    elif outcome == "pending": where.append("outcome IS NULL")
    elif outcome == "conflicts": where.append("trace_json LIKE '%\"conflicts\":[{%'")
    sql = "SELECT * FROM decisions" + (" WHERE " + " AND ".join(where) if where else "")
    total = db.q("SELECT COUNT(*) c FROM (" + sql + ")", tuple(args))[0]["c"]
    rows = db.q(sql + " ORDER BY seq DESC LIMIT ? OFFSET ?", tuple(args) + (limit, offset))
    return {"total": total, "items": [summarize(r) for r in rows]}


def _get(did):
    r = db.q("SELECT * FROM decisions WHERE id=?", (did,))
    if not r:
        raise HTTPException(404, "decision not found")
    return r[0]


@app.get("/api/decisions/{did}")
def api_decision(did: str):
    r = _get(did)
    out = {"summary": summarize(r), "trace": r["trace_json"], "graph": r["graph_json"],
           "narrative": r["narrative_json"], "outcome": None, "attribution": r["attribution_json"],
           "case": r["case_json"]}
    if r["outcome"]:
        out["outcome"] = {"actual": r["outcome"], "at": r["outcome_at"], "proposal_correct": r["correct"],
                          "predicted": r["proposed"], "verified_evidence": r["verified_json"]}
    if r["rerun_of"]:
        old = _get(r["rerun_of"])
        out["rerun_of"] = {"id": old["id"], "decision": old["decision"], "confidence": old["confidence"]}
    out["reruns"] = [{"id": x["id"], "decision": x["decision"], "confidence": x["confidence"]}
                     for x in db.q("SELECT id, decision, confidence FROM decisions WHERE rerun_of=?", (did,))]
    return out


@app.post("/api/decisions/{did}/rerun")
def api_rerun(did: str):
    r = _get(did)
    new_id, _ = record_decision(r["case_json"], rerun_of=did)
    return {"id": new_id, "old": {"decision": r["decision"], "confidence": r["confidence"]}}


@app.post("/api/decisions/{did}/counterfactual")
def api_counterfactual(did: str):
    """On-demand counterfactual audit for ANY decision: drop every combination of sources and see what flips."""
    r = _get(did)
    return feedback.counterfactual_attribution(r, state.knowledge())


@app.post("/api/decisions/{did}/narrative")
def api_narrative(did: str):
    r = _get(did)
    tr = r["trace_json"]
    allowed = [e["id"] for e in tr["evidence"]] + [p["rule"] for p in tr["policy_constraints"]]
    facts = "\n".join([f"Decision: {tr['decision']} (confidence {tr['confidence']:.2f})"] + tr["reasoning_path"])
    text, grounded = llm.narrate(facts, allowed)
    if text and grounded:
        nar = {"text": text, "source": "ollama:" + (llm.status()["model"] or ""), "grounded": True}
    else:
        why = "Ollama is not running" if text is None else "the model cited an unknown ID, so its text was rejected"
        nar = {"text": template_narrative(tr), "source": "template", "grounded": True, "note": why}
    db.x("UPDATE decisions SET narrative_json=? WHERE id=?", (json.dumps(nar), did))
    return nar


def template_narrative(tr):
    parts = [f"{tr['decision']} with {tr['confidence']:.0%} confidence."]
    if tr["policy_mandated"]:
        failed = [p["rule"] for p in tr["policy_constraints"] if p["status"] == "fail"]
        parts.append(f"Policy rule(s) {', '.join(failed)} failed, which forces a rejection.")
    elif tr["proposed_decision"] != "UNDETERMINED":
        parts.append(f"The risk model estimates a {tr['model']['p_default']:.0%} chance of default.")
    if tr["conflicts"]:
        c = tr["conflicts"][0]
        parts.append(f"{len(tr['conflicts'])} evidence conflict(s) lowered confidence; the largest is {c['between'][0]} vs "
                     f"{c['between'][1]} on {c['field'].replace('_', ' ')} (suspect {c['suspect']}).")
    if tr["missing_info"]:
        parts.append("Missing: " + ", ".join(m.replace("_", " ") for m in tr["missing_info"]) + ".")
    if tr["escalation_reason"]:
        parts.append("Sent to a human reviewer: " + tr["escalation_reason"] + ".")
    return " ".join(parts)


@app.post("/api/decisions/{did}/outcome")
def api_outcome(did: str, req: OutcomeReq):
    if req.outcome not in ("repaid", "default"):
        raise HTTPException(400, "outcome must be 'repaid' or 'default'")
    r = _get(did)
    if r["outcome"]:
        raise HTTPException(409, "outcome already recorded")
    res = feedback.apply_outcome(r, req.outcome, req.verified or None)
    feedback.refit_calibrator()
    state.snapshot_trust(db.get_param("round", 0), f"After {did}")
    return res


@app.post("/api/analyze")
def api_analyze(req: CaseReq):
    docs = {}
    for src, fields in req.sources.items():
        if src not in config.SOURCES:
            raise HTTPException(400, f"unknown source {src}")
        clean = {k: v for k, v in fields.items() if v not in (None, "")}
        if clean:
            docs[src] = synth.render_document(src, clean, req.applicant, "the employer")
    if not docs:
        raise HTTPException(400, "provide at least one source document")
    case = {"case_id": f"MANUAL-{datetime.now().strftime('%H%M%S')}", "applicant": req.applicant,
            "requested_amount": req.requested_amount, "tenure_months": req.tenure_months, "documents": docs}
    did, trace = record_decision(case, use_llm=req.use_llm)
    narrative = None
    if llm.status()["available"]:
        narrative = api_narrative(did)
    return {"id": did, "decision": trace["decision"], "confidence": trace["confidence"], "narrative": narrative}


@app.post("/api/extract")
def api_extract(req: ExtractReq):
    claims, method = evidence.extract_claims(req.text, req.use_llm)
    return {"claims": claims, "method": method, "ollama": llm.status()["available"]}


@app.get("/api/audit/verify")
def api_verify(tamper: Optional[str] = None):
    return audit.verify_chain(tamper)


@app.get("/api/audit/chain")
def api_chain(limit: int = 60):
    rows = db.q("SELECT id, created_at, decision, prev_hash, hash FROM decisions ORDER BY seq DESC LIMIT ?", (limit,))
    return {"items": rows}


@app.get("/api/model")
def api_model():
    m = model_mod.load()
    return {"features": m["features"], "importance": m["importance"], "base_rate": m["base_rate"]}
