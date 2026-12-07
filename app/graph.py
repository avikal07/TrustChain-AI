"""Evidence resolution, conflict detection, gap detection and the evidence graph (networkx)."""
from itertools import combinations
import networkx as nx
from . import config

TOL = {"monthly_income": ("rel", 0.12), "existing_emi": ("rel", 0.20), "credit_score": ("abs", 30),
       "age": ("abs", 1), "employment_years": ("abs", 1.5)}


def trust_of(trust, src):
    return trust.get(src, config.SOURCES[src]["prior"])


def by_field(evidence):
    d = {}
    for e in evidence:
        d.setdefault(e["field"], []).append(e)
    return d


def resolve(evidence, trust):
    """Trust-weighted consensus per field (weight = reliability^3, so weak sources fade quickly)."""
    out = {}
    for f, items in by_field(evidence).items():
        ws = [max(trust_of(trust, e["source"]), 0.02) ** 3 for e in items]
        tot = sum(ws)
        if f in config.NUMERIC_FIELDS:
            val = sum(w * e["value"] for w, e in zip(ws, items)) / tot
            val = round(val, -1) if f in ("monthly_income", "existing_emi") else round(val, 1)
        elif f == "employment_verified":
            val = any(e["value"] is True for e in items)
        else:
            votes = {}
            for w, e in zip(ws, items):
                votes[e["value"]] = votes.get(e["value"], 0) + w
            val = max(votes, key=votes.get)
        out[f] = {"value": val, "evidence": [e["id"] for e in items],
                  "weights": {e["id"]: round(w / tot, 3) for w, e in zip(ws, items)}}
    return out


def detect_conflicts(evidence, trust, resolved=None):
    conflicts = []
    for f, items in by_field(evidence).items():
        for a, b in combinations(items, 2):
            if a["source"] == b["source"]:
                continue
            if f in TOL:
                kind, tol = TOL[f]
                d = abs(a["value"] - b["value"])
                if kind == "rel":
                    d = d / max(abs(a["value"]), abs(b["value"]), 1e-9)
                if d <= tol:
                    continue
                base = min(1.0, d / (tol * 4))
            elif f in ("employment_status", "employment_verified"):
                if a["value"] == b["value"]:
                    continue
                base = 0.8
            else:
                continue
            ra, rb = trust_of(trust, a["source"]), trust_of(trust, b["source"])
            sev = round(base * (ra + rb) / 2, 3)
            suspect = a if ra < rb else b
            conflicts.append({
                "id": f"C{len(conflicts) + 1}", "field": f, "between": [a["id"], b["id"]],
                "values": [a["value"], b["value"]], "sources": [a["source"], b["source"]],
                "type": f"{f}_mismatch", "severity": sev, "suspect": suspect["id"],
                "detail": f"{config.FIELD_LABELS[f]}: {a['source']} says {a['value']}, {b['source']} says {b['value']}"})
    return conflicts


def conflict_penalty(conflicts, weight=1.0, fields=None):
    p = 1.0
    for c in conflicts:
        if fields is not None and c["field"] not in fields:
            continue
        p *= 1 - min(0.95, c["severity"] * weight)
    return round(1 - p, 4)


def detect_missing(evidence, bump=None):
    bump = bump or {}
    fields = by_field(evidence)
    missing, uncorroborated, w = [], [], 0.0
    for f, base in config.REQUIRED.items():
        wt = min(0.5, base * (1 + bump.get(f, 0)))
        if f not in fields:
            missing.append(f)
            w += wt
        elif len(fields[f]) == 1 and fields[f][0]["source_type"] == "self_reported":
            uncorroborated.append(f)
            w += 0.3 * wt
    return {"missing": missing, "uncorroborated": uncorroborated, "weight": round(min(1.0, w), 4)}


def build_graph(evidence, resolved, conflicts, rules, decision, trust, decision_id="D"):
    """Evidence graph: Source -> Evidence -> Claim -> Rule -> Decision, plus contradicts edges."""
    G = nx.DiGraph()
    used = {i for r in resolved.values() for i in r["evidence"]}
    for src in {e["source"] for e in evidence}:
        G.add_node(f"S:{src}", kind="source", label=f"{config.SOURCES[src]['label']}\ntrust {trust_of(trust, src):.2f}")
    suspects = {c["suspect"] for c in conflicts}
    for e in evidence:
        val = e["value"] if not isinstance(e["value"], float) else f"{e['value']:,.1f}".rstrip("0").rstrip(".")
        G.add_node(e["id"], kind="evidence", label=f"{e['id']}\n{e['field']}={val}",
                   suspect=e["id"] in suspects)
        G.add_edge(f"S:{e['source']}", e["id"], rel="derived_from")
    for f, r in resolved.items():
        cid = f"F:{f}"
        v = r["value"]
        G.add_node(cid, kind="claim", label=f"{config.FIELD_LABELS[f]}\n{v:,.1f}".rstrip("0").rstrip(".")
                   if isinstance(v, float) else f"{config.FIELD_LABELS[f]}\n{v}")
        for i in r["evidence"]:
            rel = "contradicts" if i in suspects else "supports"
            G.add_edge(i, cid, rel=rel)
    for c in conflicts:
        G.add_edge(c["between"][0], c["between"][1], rel="conflicts_with", severity=c["severity"], cid=c["id"])
    for r in rules:
        G.add_node(r["id"], kind="rule", status=r["status"], label=f"{r['id']}\n{r['status']}")
        for f in r["fields"]:
            if f"F:{f}" in G:
                G.add_edge(f"F:{f}", r["id"], rel="constrained_by")
        G.add_edge(r["id"], decision_id, rel="constrains")
    G.add_node(decision_id, kind="decision", label=f"{decision_id}\n{decision}")
    return G


def graph_to_json(G):
    nodes = [{"id": n, **d} for n, d in G.nodes(data=True)]
    edges = [{"from": a, "to": b, **d} for a, b, d in G.edges(data=True)]
    return {"nodes": nodes, "edges": edges}
