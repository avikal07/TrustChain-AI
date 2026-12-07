"""Knowledge state: what the system currently believes (source trust, tuned params, calibrator)."""
import copy
from . import config, db, model as model_mod


def init_state(reset=False):
    if reset:
        db.wipe()
    if not db.q("SELECT name FROM sources"):
        for name, s in config.SOURCES.items():
            a = s["prior"] * config.PRIOR_STRENGTH
            db.x("INSERT INTO sources(name,alpha,beta,prior,n) VALUES(?,?,?,?,0)",
                 (name, a, config.PRIOR_STRENGTH - a, s["prior"]))
        snapshot_trust(0, "Prior")
    if db.get_param("params") is None:
        db.set_param("params", copy.deepcopy(config.DEFAULT_PARAMS))
    if db.get_param("round") is None:
        db.set_param("round", 0)
    if db.get_param("counter") is None:
        db.set_param("counter", 0)


def snapshot_trust(step, label):
    for r in db.q("SELECT * FROM sources"):
        db.x("INSERT INTO trust_history(step,label,source,mean,alpha,beta) VALUES(?,?,?,?,?,?)",
             (step, label, r["name"], r["alpha"] / (r["alpha"] + r["beta"]), r["alpha"], r["beta"]))


def trust_means():
    return {r["name"]: r["alpha"] / (r["alpha"] + r["beta"]) for r in db.q("SELECT * FROM sources")}


def knowledge():
    return {"trust": trust_means(), "params": db.get_param("params"),
            "calibrator": db.get_param("calibrator"), "model": model_mod.load()}


def frozen(trace_snapshot, base):
    """Rebuild the knowledge that was in force when a decision was made (for counterfactual audits)."""
    k = dict(base)
    k["trust"] = trace_snapshot["trust"]
    k["params"] = {"conflict_weight": trace_snapshot["conflict_weight"],
                   "missing_bump": trace_snapshot["missing_bump"],
                   "rule_buffer": trace_snapshot["rule_buffer"]}
    k["calibrator"] = None
    return k
