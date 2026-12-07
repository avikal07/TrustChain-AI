"""Decision engine: policy rules (hard) + calibrated ML risk + evidence-quality confidence."""
import numpy as np
from . import config, graph, policy, model as model_mod
from .evidence import build_evidence


def _calibrate(raw, cal):
    if not cal:
        return raw
    return float(np.clip(np.interp(raw, cal["x"], cal["y"]), 0.03, 0.97))


def analyze(case, evidence, K, drop=()):
    ev = [e for e in evidence if e["source"] not in drop]
    trust, P = K["trust"], K["params"]
    resolved = graph.resolve(ev, trust)
    conflicts = graph.detect_conflicts(ev, trust)
    cw = P["conflict_weight"]
    pen = graph.conflict_penalty(conflicts, cw)
    gaps = graph.detect_missing(ev, P["missing_bump"])
    rules = policy.evaluate(resolved, case, P["rule_buffer"])
    vals = {k: v["value"] for k, v in resolved.items()}
    feats = model_mod.feature_vector(vals, case)
    p_def, contrib = model_mod.predict(K["model"], feats)
    failed = [r for r in rules if r["status"] == "fail"]
    unknown = [r for r in rules if r["status"] == "unknown"]
    miss_mand = [f for f in config.MANDATORY if f not in resolved]
    avg_rel = (sum(graph.trust_of(trust, e["source"]) for e in ev) / len(ev)) if ev else 0.0

    forced, mandated = None, False
    if miss_mand:
        proposed, forced = "UNDETERMINED", "mandatory evidence missing: " + ", ".join(miss_mand)
    elif failed:
        proposed, mandated = "REJECT", True
    else:
        proposed = "APPROVE" if p_def < config.THRESH_APPROVE_P else "REJECT"
        if unknown:
            forced = "policy cannot be verified: " + ", ".join(r["id"] for r in unknown)

    if mandated:
        fl = {f for r in failed for f in r["fields"]}
        pen_f = graph.conflict_penalty(conflicts, cw, fl)
        used = [e for e in ev if e["field"] in fl]
        rel_f = sum(graph.trust_of(trust, e["source"]) for e in used) / max(1, len(used))
        factors = {"policy_certainty": 0.97, "coverage": 1.0,
                   "conflict": round(1 - 0.3 * pen_f, 4), "reliability": round(0.5 + 0.5 * rel_f, 4)}
        model_conf = 0.97
    else:
        model_conf = 0.5 if proposed == "UNDETERMINED" else (1 - p_def if proposed == "APPROVE" else p_def)
        factors = {"model": round(model_conf, 4), "coverage": round(1 - 0.6 * gaps["weight"], 4),
                   "conflict": round(1 - 0.3 * pen, 4), "reliability": round(0.5 + 0.5 * avg_rel, 4)}
    raw = float(np.prod(list(factors.values())))
    judgement = not mandated and proposed != "UNDETERMINED"
    confidence = _calibrate(raw, K["calibrator"]) if judgement else raw
    confidence = float(np.clip(confidence, 0.01, 0.99))

    if forced:
        decision = "ESCALATE"
    elif confidence < config.ESCALATE_BELOW:
        decision, forced = "ESCALATE", f"confidence {confidence:.2f} below {config.ESCALATE_BELOW}"
    else:
        decision = proposed
    epistemic = 1 - factors["coverage"] * factors["conflict"] * factors["reliability"]
    aleatoric = (1 - model_conf) if judgement else 0.03
    return {
        "resolved": resolved, "conflicts": conflicts, "conflict_penalty": pen, "gaps": gaps, "rules": rules,
        "features": dict(zip(model_mod.FEATURES, [None if f is None else round(float(f), 4) for f in feats])),
        "feature_contrib": contrib, "p_default": round(p_def, 4), "proposed": proposed,
        "mandated": mandated, "judgement": judgement, "factors": factors, "raw_confidence": round(raw, 4),
        "confidence": round(confidence, 4), "calibrated": bool(K["calibrator"]) and judgement,
        "decision": decision, "escalation_reason": forced if decision == "ESCALATE" else None,
        "uncertainty": {"epistemic": round(float(epistemic), 4), "aleatoric": round(float(aleatoric), 4)},
        "avg_reliability": round(avg_rel, 4), "failed_rules": [r["id"] for r in failed],
    }


def reasoning_path(r, ev, trust):
    steps = []
    for f, x in r["resolved"].items():
        parts = ", ".join(f"{i}({next(e['source'] for e in ev if e['id'] == i)} w={w:.2f})"
                          for i, w in x["weights"].items())
        v = f"{x['value']:,.1f}".rstrip("0").rstrip(".") if isinstance(x["value"], float) else x["value"]
        steps.append(f"{','.join(x['evidence'])} -> {f}={v}  [trust-weighted: {parts}]")
    for c in r["conflicts"]:
        steps.append(f"{c['id']}: {c['between'][0]} vs {c['between'][1]} disagree on {c['field']} "
                     f"(severity {c['severity']:.2f}, suspect {c['suspect']})")
    for rule in r["rules"]:
        steps.append(f"{rule['id']} {rule['name']}: {rule['status']} ({rule['detail']})")
    if r["gaps"]["missing"]:
        steps.append("missing information: " + ", ".join(r["gaps"]["missing"]))
    if r["mandated"]:
        steps.append(f"policy failure {','.join(r['failed_rules'])} is a hard constraint -> REJECT regardless of model")
    elif r["proposed"] != "UNDETERMINED":
        steps.append(f"model: calibrated P(default)={r['p_default']:.3f} -> proposes {r['proposed']}")
    f = r["factors"]
    steps.append("confidence = " + " x ".join(f"{k} {v:.2f}" for k, v in f.items()) +
                 f" = {r['raw_confidence']:.2f}" + (f" -> calibrated {r['confidence']:.2f}" if r["calibrated"] else ""))
    steps.append(f"decision: {r['decision']}" + (f" ({r['escalation_reason']})" if r["escalation_reason"] else ""))
    return steps


def decide_case(case, K, use_llm=False):
    evidence = build_evidence(case, use_llm)
    return analyze(case, evidence, K), evidence
