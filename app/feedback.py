"""Outcome feedback: compare predicted vs actual, update source trust, refit calibration,
attribute errors by counterfactual ablation, and apply targeted fixes."""
import itertools, json
from datetime import datetime, timezone
import numpy as np
from sklearn.isotonic import IsotonicRegression
from . import db, state, engine, config

VERIFY_TOL = {"monthly_income": ("rel", 0.08), "existing_emi": ("rel", 0.12), "credit_score": ("abs", 25),
              "age": ("abs", 1), "employment_years": ("abs", 1.0)}
CAUSE_ORDER = ["bad_evidence", "ignored_conflict", "missing_information", "rule_flaw", "model_miscalibration"]
CAUSE_LABELS = {"bad_evidence": "Bad evidence", "ignored_conflict": "Ignored conflict",
                "missing_information": "Missing information", "rule_flaw": "Rule flaw",
                "model_miscalibration": "Model miscalibration", "irreducible_noise": "Irreducible noise"}


def _is_right(field, value, truth):
    if field not in truth:
        return None
    t = truth[field]
    if field in VERIFY_TOL:
        kind, tol = VERIFY_TOL[field]
        d = abs(value - t)
        return (d / max(abs(t), 1e-9) if kind == "rel" else d) <= tol
    return value == t


def was_correct(proposed, mandated, outcome):
    if mandated or proposed == "UNDETERMINED":
        return None
    return int((proposed == "APPROVE" and outcome == "repaid") or (proposed == "REJECT" and outcome == "default"))


# ---------------------------------------------------------------- error attribution
def counterfactual_attribution(row, base_K, truth=None, wrong_ids=()):
    """Re-run the decision with every non-empty subset of sources removed. A removal that flips the
    substantive decision (APPROVE<->REJECT) is a counterfactual cause; shares are weighted 1/|subset|
    so minimal explanations dominate."""
    tr = row["trace_json"]
    K = state.frozen(tr["knowledge_snapshot"], base_K)
    case = {**row["case_json"]}
    ev = [{k: v for k, v in e.items() if k not in ("used", "reliability")} for e in tr["evidence"]]
    sources = sorted({e["source"] for e in ev})
    original = tr["proposed_decision"]
    score, flips, runs = {s: 0.0 for s in sources}, 0, 0
    for k in range(1, len(sources)):
        for sub in itertools.combinations(sources, k):
            runs += 1
            r = engine.analyze(case, ev, K, drop=sub)
            if r["proposed"] in ("APPROVE", "REJECT") and r["proposed"] != original:
                flips += 1
                for s in sub:
                    score[s] += 1.0 / len(sub)
    tot = sum(score.values())
    shares = {s: round(v / tot, 3) for s, v in score.items() if v > 0} if tot else {}
    top = max(shares, key=shares.get) if shares else None
    # second test: replace the evidence that verification proved wrong by the verified truth and re-run
    correction_flips = False
    if truth and wrong_ids:
        fixed = [{**e, "value": truth[e["field"]]} if e["id"] in wrong_ids and e["field"] in truth else e for e in ev]
        r2 = engine.analyze(case, fixed, K)
        correction_flips = r2["proposed"] in ("APPROVE", "REJECT") and r2["proposed"] != original
        if correction_flips and top is None:
            r0 = engine.analyze(case, ev, K)
            w = {i: wt for x in r0["resolved"].values() for i, wt in x["weights"].items() if i in wrong_ids}
            if w:
                best = max(w, key=w.get)
                top = next(e["source"] for e in ev if e["id"] == best)
                shares = {top: 1.0}
    return {"runs": runs + (1 if correction_flips or (truth and wrong_ids) else 0), "flips": flips,
            "shares": shares, "top_source": top, "correction_flips": correction_flips}


def classify_failure(row, att, wrong_sources):
    """Only causes that pass a causal test are reported. Everything else is irreducible noise."""
    tr = row["trace_json"]
    causes = {}
    culprit = att["top_source"]
    suspected = wrong_sources is None  # no verified truth supplied: fall back to counterfactual flips alone
    if att["correction_flips"] or (culprit and (suspected and att["flips"] or (not suspected and culprit in wrong_sources))):
        pct = f" ({att['shares'][culprit]:.0%} of counterfactual flips)" if culprit in att["shares"] else ""
        causes["bad_evidence"] = f"{culprit} supplied evidence that drove the decision{pct}"
    suspects_src = {c["sources"][c["between"].index(c["suspect"])] for c in tr["conflicts"] if c["severity"] >= 0.2}
    if tr["decision"] != "ESCALATE" and culprit and culprit in suspects_src:
        pen = 1 - tr["confidence_factors"].get("conflict", 1)
        causes["ignored_conflict"] = f"conflict on {culprit} was flagged but only reduced confidence by {pen:.0%}"
    if tr["decision"] != "ESCALATE" and (tr["missing_info"] or tr["uncorroborated"]) and \
            sum(1 for f in tr["missing_info"]) and 1 - tr["confidence_factors"].get("coverage", 1) >= 0.09 and \
            tr["model"]["p_default"] >= 0.08:
        causes["missing_information"] = "known gaps: " + ", ".join(tr["missing_info"])
    thin = [p for p in tr["policy_constraints"] if p["status"] == "pass" and p["margin"] is not None and p["margin"] < 0.05]
    if thin and tr["decision"] == "APPROVE" and tr["model"]["p_default"] >= 0.08:
        causes["rule_flaw"] = "rule(s) passed with thin margin: " + ", ".join(p["rule"] for p in thin)
    if not causes and tr["confidence"] >= 0.85 and tr["model"]["p_default"] >= 0.10:
        causes["model_miscalibration"] = f"overconfident ({tr['confidence']:.2f}) yet wrong"
    primary = next((c for c in CAUSE_ORDER if c in causes), "irreducible_noise")
    return primary, causes


def apply_fix(primary, causes, tr, att):
    P = db.get_param("params")
    notes = []
    if "bad_evidence" in causes:
        notes.append("source trust lowered via Beta update")
    if "ignored_conflict" in causes:
        P["conflict_weight"] = round(min(2.0, P["conflict_weight"] + 0.03), 3)
        notes.append(f"conflict weight raised to {P['conflict_weight']}")
    if "missing_information" in causes:
        for f in tr["missing_info"]:
            P["missing_bump"][f] = round(min(1.5, P["missing_bump"].get(f, 0) + 0.05), 3)
        notes.append("weight of missing fields increased")
    if "rule_flaw" in causes:
        for p in tr["policy_constraints"]:
            if p["status"] == "pass" and p["margin"] is not None and p["margin"] < 0.05 and p["rule"] in ("R2", "R3", "R4"):
                P["rule_buffer"][p["rule"]] = round(min(0.05, P["rule_buffer"].get(p["rule"], 0) + 0.005), 3)
        notes.append("thin-margin rule thresholds tightened")
    if "model_miscalibration" in causes:
        notes.append("calibrator refit will lower confidence in this range")
    if primary == "irreducible_noise":
        notes.append("no systematic cause found; kept as aleatoric uncertainty")
    db.set_param("params", P)
    return "; ".join(notes)


# ---------------------------------------------------------------- trust + calibration
def update_trust(tr, truth):
    verified, wrong = {}, set()
    for e in tr["evidence"]:
        ok = _is_right(e["field"], e["value"], truth)
        if ok is None:
            continue
        verified[e["id"]] = bool(ok)
        col = "alpha" if ok else "beta"
        db.x(f"UPDATE sources SET {col}={col}+1, n=n+1 WHERE name=?", (e["source"],))
        if not ok:
            wrong.add(e["source"])
    return verified, wrong


def refit_calibrator():
    rows = db.q("SELECT raw_conf, correct FROM decisions WHERE correct IS NOT NULL AND outcome IS NOT NULL")
    if len(rows) < config.CALIBRATOR_MIN_SAMPLES:
        return None
    x = np.array([r["raw_conf"] for r in rows]); y = np.array([r["correct"] for r in rows], float)
    iso = IsotonicRegression(out_of_bounds="clip", y_min=0.03, y_max=0.97).fit(x, y)
    cal = {"x": iso.X_thresholds_.tolist(), "y": iso.y_thresholds_.tolist(), "n": len(rows)}
    db.set_param("calibrator", cal)
    return cal


# ---------------------------------------------------------------- applying outcomes
def apply_outcome(row, outcome, truth=None, K=None):
    """Record the real outcome of one decision and learn from it."""
    K = K or state.knowledge()
    tr = row["trace_json"]
    correct = was_correct(tr["proposed_decision"], tr["policy_mandated"], outcome)
    verified, wrong, wrong_ids = ({}, set(), set())
    if truth:
        verified, wrong = update_trust(tr, truth)
        wrong_ids = {i for i, ok in verified.items() if not ok}
    att = None
    failed = correct == 0 and row["decision"] != "ESCALATE"
    if failed:
        cf = counterfactual_attribution(row, K, truth, wrong_ids)
        primary, causes = classify_failure(row, cf, wrong if truth else None)
        fix = apply_fix(primary, causes, tr, cf)
        att = {"primary_cause": primary, "cause_label": CAUSE_LABELS[primary], "causes": causes,
               "counterfactual": cf, "culprit_source": cf["top_source"], "fix_applied": fix,
               "evidence_wrong": sorted(wrong), "truth_known": bool(truth)}
    elif correct == 0:
        att = {"primary_cause": "caught_by_escalation", "cause_label": "Escalated before harm",
               "note": "The model's proposal would have been wrong; escalation to a human avoided it."}
    db.x("UPDATE decisions SET outcome=?, outcome_at=?, correct=?, attribution_json=?, verified_json=? WHERE id=?",
         (outcome, datetime.now(timezone.utc).isoformat(timespec="seconds"), correct,
          None if att is None else json.dumps(att), json.dumps(verified), row["id"]))
    return {"correct": correct, "attribution": att}


def fast_forward():
    """Simulate time passing: reveal outcomes of all pending simulated decisions, then learn."""
    rnd = db.get_param("round", 0)
    pending = db.q("SELECT * FROM decisions WHERE outcome IS NULL AND hidden_json IS NOT NULL AND round=? ORDER BY seq", (rnd,))
    K = state.knowledge()
    n_fail = 0
    for row in pending:
        h = row["hidden_json"]
        res = apply_outcome(row, h["outcome"], h["truth"], K)
        n_fail += res["attribution"] is not None and res["attribution"].get("primary_cause") != "caught_by_escalation"
    cal = refit_calibrator()
    state.snapshot_trust(rnd + 1, f"After round {rnd}")
    db.set_param("round", rnd + 1)
    return {"revealed": len(pending), "failures": n_fail, "calibrator_samples": (cal or {}).get("n", 0),
            "next_round": rnd + 1}


# ---------------------------------------------------------------- metrics
def _ece(conf, corr, bins=10):
    conf, corr = np.array(conf), np.array(corr, float)
    edges, ece, curve = np.linspace(0, 1, bins + 1), 0.0, []
    for i in range(bins):
        m = (conf >= edges[i]) & ((conf < edges[i + 1]) if i < bins - 1 else (conf <= edges[i + 1]))
        if m.sum():
            ece += m.mean() * abs(conf[m].mean() - corr[m].mean())
            curve.append({"conf": round(float(conf[m].mean()), 3), "acc": round(float(corr[m].mean()), 3), "n": int(m.sum())})
    return float(ece), curve


def round_metrics(rnd):
    rows = db.q("SELECT decision, proposed, mandated, raw_conf, confidence, outcome, correct FROM decisions WHERE round=? AND rerun_of IS NULL", (rnd,))
    m = {"round": rnd, "decisions": len(rows),
         "approve": sum(r["decision"] == "APPROVE" for r in rows), "reject": sum(r["decision"] == "REJECT" for r in rows),
         "escalate": sum(r["decision"] == "ESCALATE" for r in rows)}
    m["escalation_rate"] = round(m["escalate"] / len(rows), 3) if rows else 0
    judged = [r for r in rows if r["correct"] is not None]
    m["judged"] = len(judged)
    if judged:
        conf = [r["confidence"] for r in judged]; corr = [r["correct"] for r in judged]
        m["brier"] = round(float(np.mean((np.array(conf) - np.array(corr)) ** 2)), 4)
        m["brier_raw"] = round(float(np.mean((np.array([r["raw_conf"] for r in judged]) - np.array(corr)) ** 2)), 4)
        e, curve = _ece(conf, corr)
        m["ece"], m["curve"] = round(e, 4), curve
        m["avg_confidence"] = round(float(np.mean(conf)), 3)
        auto = [r for r in judged if r["decision"] != "ESCALATE"]
        esc = [r for r in judged if r["decision"] == "ESCALATE"]
        m["auto_decisions"] = len(auto)
        m["auto_accuracy"] = round(float(np.mean([r["correct"] for r in auto])), 3) if auto else None
        m["escalated_judged"] = len(esc)
        m["escalation_value"] = round(float(np.mean([1 - r["correct"] for r in esc])), 3) if esc else None
        m["failures"] = sum(1 for r in auto if r["correct"] == 0)
    return m


def metrics():
    rounds = [r["round"] for r in db.q("SELECT DISTINCT round FROM decisions WHERE rerun_of IS NULL ORDER BY round")]
    per_round = [round_metrics(r) for r in rounds]
    # trust history
    hist = {}
    for r in db.q("SELECT step, label, source, mean FROM trust_history ORDER BY id"):
        hist.setdefault(r["source"], []).append({"step": r["step"], "label": r["label"], "mean": round(r["mean"], 4)})
    sources = [{"name": r["name"], "label": config.SOURCES[r["name"]]["label"], "type": config.SOURCES[r["name"]]["type"],
                "prior": r["prior"], "trust": round(r["alpha"] / (r["alpha"] + r["beta"]), 3),
                "alpha": round(r["alpha"], 1), "beta": round(r["beta"], 1), "n": r["n"]} for r in db.q("SELECT * FROM sources")]
    # attribution
    rows = db.q("SELECT attribution_json, planted_json FROM decisions WHERE attribution_json IS NOT NULL")
    causes, culprits, acc_n, acc_ok = {}, {}, 0, 0
    for r in rows:
        a = r["attribution_json"]
        if a["primary_cause"] == "caught_by_escalation":
            continue
        causes[a["cause_label"]] = causes.get(a["cause_label"], 0) + 1
        if a.get("culprit_source"):
            culprits[a["culprit_source"]] = culprits.get(a["culprit_source"], 0) + 1
        pl = r["planted_json"]
        if pl and a.get("counterfactual", {}).get("correction_flips"):
            acc_n += 1  # ground truth: correcting the planted distortion really changes the decision
            acc_ok += a.get("culprit_source") in {d["source"] for d in pl["distortions"]}
    # conflict detection vs planted
    tp = fp = fn = 0
    for r in db.q("SELECT trace_json, planted_json FROM decisions WHERE planted_json IS NOT NULL AND rerun_of IS NULL"):
        tr, pl = r["trace_json"], r["planted_json"]
        cnt = {}
        for e in tr["evidence"]:
            cnt[e["field"]] = cnt.get(e["field"], 0) + 1
        truth = {d["field"] for d in pl["distortions"] if cnt.get(d["field"], 0) >= 2}
        pred = {c["field"] for c in tr["conflicts"]}
        tp += len(truth & pred); fp += len(pred - truth); fn += len(truth - pred)
    chain = None
    return {
        "current_round": db.get_param("round", 0), "per_round": per_round, "trust_history": hist, "sources": sources,
        "attribution": {"causes": causes, "culprits": culprits, "planted_cases": acc_n,
                        "accuracy": round(acc_ok / acc_n, 3) if acc_n else None, "failures": sum(causes.values())},
        "conflict_detection": {"precision": round(tp / (tp + fp), 3) if tp + fp else None,
                               "recall": round(tp / (tp + fn), 3) if tp + fn else None, "tp": tp, "fp": fp, "fn": fn},
        "totals": {"decisions": db.q("SELECT COUNT(*) c FROM decisions")[0]["c"],
                   "with_outcome": db.q("SELECT COUNT(*) c FROM decisions WHERE outcome IS NOT NULL")[0]["c"]},
        "params": db.get_param("params"), "calibrator": {"n": (db.get_param("calibrator") or {}).get("n", 0)},
    }
