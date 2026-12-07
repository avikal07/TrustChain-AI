"""Risk model: logistic regression trained on *verified* historical loans, then isotonic-calibrated.
Inference is pure numpy so counterfactual audits (hundreds of re-runs) stay fast."""
import json
import numpy as np
from sklearn.linear_model import LogisticRegression
from sklearn.isotonic import IsotonicRegression
from . import config, synth
from .policy import monthly_emi

FEATURES = ["log_income", "credit_score", "dti", "employment_years", "loan_to_income", "age"]


def feature_vector(v, case):
    """v: dict of resolved values. Returns list (None where unavailable)."""
    inc = v.get("monthly_income")
    emi_new = monthly_emi(case["requested_amount"], case["tenure_months"])
    dti = None if inc is None else ((v.get("existing_emi") or 0) + emi_new) / inc
    return [None if inc is None else float(np.log(inc)), v.get("credit_score"), dti,
            v.get("employment_years"), None if inc is None else case["requested_amount"] / (inc * 12),
            v.get("age")]


def train(n=6000, seed=7):
    rng = np.random.default_rng(seed)
    X, y = [], []
    for _ in range(n):
        t = synth.sample_truth(rng)
        # verified historical records: true values with small measurement noise
        vals = {"monthly_income": t["monthly_income"] * (1 + rng.normal(0, 0.02)),
                "credit_score": t["credit_score"] + rng.normal(0, 3),
                "existing_emi": t["existing_emi"] * (1 + rng.normal(0, 0.02)),
                "employment_years": t["employment_years"], "age": t["age"]}
        case = {"requested_amount": t["requested_amount"], "tenure_months": t["tenure_months"]}
        X.append(feature_vector(vals, case))
        y.append(1 if rng.random() < synth.p_default(t) else 0)
    X, y = np.array(X, float), np.array(y)
    cut = int(n * 0.7)
    mean, std = X[:cut].mean(0), X[:cut].std(0) + 1e-9
    lr = LogisticRegression(C=1.0, max_iter=500).fit((X[:cut] - mean) / std, y[:cut])
    raw = lr.predict_proba((X[cut:] - mean) / std)[:, 1]
    iso = IsotonicRegression(out_of_bounds="clip", y_min=0.005, y_max=0.995).fit(raw, y[cut:])
    model = {"mean": mean.tolist(), "std": std.tolist(), "w": lr.coef_[0].tolist(), "b": float(lr.intercept_[0]),
             "iso_x": iso.X_thresholds_.tolist(), "iso_y": iso.y_thresholds_.tolist(),
             "median": np.median(X, 0).tolist(), "base_rate": float(y.mean()), "features": FEATURES,
             "importance": dict(zip(FEATURES, lr.coef_[0].round(3).tolist()))}
    config.MODEL_PATH.write_text(json.dumps(model))
    return model


def load(force=False):
    if config.MODEL_PATH.exists() and not force:
        return json.loads(config.MODEL_PATH.read_text())
    return train()


def predict(model, feats):
    x = np.array([m if f is None else f for f, m in zip(feats, model["median"])], float)
    z = float(np.dot((x - np.array(model["mean"])) / np.array(model["std"]), model["w"]) + model["b"])
    raw = 1 / (1 + np.exp(-z))
    p = float(np.interp(raw, model["iso_x"], model["iso_y"]))
    contrib = {n: round(float(((xi - m) / s) * w), 3)
               for n, xi, m, s, w in zip(model["features"], x, model["mean"], model["std"], model["w"])}
    return p, contrib
