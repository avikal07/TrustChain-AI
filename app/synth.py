"""Synthetic loan-application generator with deliberately planted problems:
conflicting documents, missing documents and one unreliable source (salary_slip)."""
import numpy as np
from . import config

FIRST = ["Aarav", "Diya", "Rohan", "Meera", "Kabir", "Ananya", "Vikram", "Isha", "Arjun", "Neha",
         "Sanjay", "Priya", "Rahul", "Kavya", "Manish", "Sneha", "Aditya", "Pooja", "Nikhil", "Tara"]
LAST = ["Sharma", "Iyer", "Nair", "Gupta", "Reddy", "Patel", "Menon", "Das", "Singh", "Rao",
        "Kulkarni", "Joshi", "Bose", "Shetty", "Verma"]
EMPLOYERS = ["Northwind Logistics", "Helio Systems", "Kaveri Textiles", "BlueArc Analytics",
             "Mantra Foods", "Orbit Retail", "Sundial Energy", "Pinecrest Health"]

TOLERANCE_MATERIAL = {"monthly_income": 0.12, "existing_emi": 0.20}


def monthly_emi(amount, tenure):
    return amount * (1 + 0.11 * tenure / 12) / tenure


def sample_truth(rng):
    income = float(np.clip(rng.lognormal(np.log(52000), 0.45), 16000, 350000))
    income = round(income, -2)
    return {
        "monthly_income": income,
        "credit_score": int(np.clip(rng.normal(690, 65), 480, 840)),
        "existing_emi": round(income * float(rng.beta(2, 7)) * 0.8, -2),
        "employment_years": round(float(np.clip(rng.gamma(2.0, 2.5), 0, 30)), 1),
        "age": int(np.clip(rng.normal(37, 9), 19, 66)),
        "employment_status": "salaried" if rng.random() < 0.8 else "self-employed",
        "employment_verified": True,
        "bank_history_months": int(rng.choice([3, 6, 12], p=[0.2, 0.45, 0.35])),
        "tenure_months": int(rng.choice([12, 24, 36, 48, 60])),
        "requested_amount": round(income * float(rng.uniform(1.0, 10.5)), -3),
    }


def p_default(t):
    dti = (t["existing_emi"] + monthly_emi(t["requested_amount"], t["tenure_months"])) / t["monthly_income"]
    z = (-3.5 + 4.6 * dti + (700 - t["credit_score"]) / 70.0 - 0.12 * t["employment_years"]
         + 0.6 * (t["monthly_income"] < 30000) + 0.4 * (t["employment_status"] == "self-employed"))
    return float(1 / (1 + np.exp(-z)))


def inr(x):
    return f"Rs. {int(round(x)):,}"


def render_document(source, f, name="Applicant", employer="Employer"):
    """Render a source document as free text (what a real extractor would see)."""
    L = []
    if source == "salary_slip":
        L = [f"SALARY SLIP - {employer}", f"Employee: {name}", "Pay period: last month"]
        if "monthly_income" in f: L.append(f"Monthly Net Salary: {inr(f['monthly_income'])}")
    elif source == "bank_statement":
        L = [f"BANK STATEMENT - account holder {name}"]
        if "bank_history_months" in f: L.append(f"Statement Period (months): {int(f['bank_history_months'])}")
        if "monthly_income" in f: L.append(f"Average Monthly Credits: {inr(f['monthly_income'])}")
        if "existing_emi" in f: L.append(f"EMI Obligations (monthly debits): {inr(f['existing_emi'])}")
    elif source == "credit_bureau":
        L = [f"CREDIT REPORT - {name}"]
        if "credit_score" in f: L.append(f"Credit Score: {int(f['credit_score'])}")
        if "existing_emi" in f: L.append(f"Existing EMI obligations: {inr(f['existing_emi'])}")
    elif source == "employer_letter":
        L = [f"EMPLOYMENT CERTIFICATE - {employer}", f"This certifies that {name} is on our rolls."]
        if "employment_verified" in f: L.append(f"Employment verified: {'Yes' if f['employment_verified'] else 'No'}")
        if "employment_years" in f: L.append(f"Years of service: {f['employment_years']}")
        if "monthly_income" in f: L.append(f"Monthly salary: {inr(f['monthly_income'])}")
    elif source == "kyc_registry":
        L = [f"KYC RECORD - {name}"]
        if "age" in f: L.append(f"Age: {int(f['age'])}")
    elif source == "application_form":
        L = [f"LOAN APPLICATION - {name}"]
        if "age" in f: L.append(f"Age: {int(f['age'])}")
        if "employment_status" in f: L.append(f"Employment type: {f['employment_status']}")
        if "employment_years" in f: L.append(f"Years of employment: {f['employment_years']}")
        if "monthly_income" in f: L.append(f"Monthly income: {inr(f['monthly_income'])}")
        if "existing_emi" in f: L.append(f"Existing EMI: {inr(f['existing_emi'])}")
    return "\n".join(L)


def generate_case(rng, idx):
    """Return (case, hidden, planted). `hidden` is never seen by the decision engine."""
    t = sample_truth(rng)
    name = f"{rng.choice(FIRST)} {rng.choice(LAST)}"
    employer = str(rng.choice(EMPLOYERS))
    inc = t["monthly_income"]
    present = {
        "application_form": True,
        "salary_slip": rng.random() < 0.88,
        "bank_statement": rng.random() < 0.80,
        "credit_bureau": rng.random() < 0.93,
        "employer_letter": rng.random() < 0.72,
        "kyc_registry": rng.random() < 0.95,
    }
    planted = {"distortions": [], "missing_sources": [s for s, p in present.items() if not p],
               "bad_source": None}

    def distort(source, field, true_v, rep_v):
        tol = TOLERANCE_MATERIAL.get(field)
        material = False
        if tol is not None:
            material = abs(rep_v - true_v) / max(abs(rep_v), abs(true_v), 1e-9) > tol
        elif field == "employment_years":
            material = abs(rep_v - true_v) > 1.5
        elif field == "age":
            material = abs(rep_v - true_v) > 1
        if material:
            planted["distortions"].append({"source": source, "field": field,
                                           "true": true_v, "reported": rep_v})
            if source == "salary_slip":
                planted["bad_source"] = "salary_slip"

    fields = {s: {} for s in config.SOURCES}
    # salary slip: the planted unreliable source (inflates income, more often for low earners)
    p_inf = 0.45 + 0.25 * (inc < 40000)
    v = inc * float(rng.uniform(1.18, 1.8)) if rng.random() < p_inf else inc * (1 + rng.normal(0, 0.015))
    fields["salary_slip"] = {"monthly_income": round(v, -2)}
    distort("salary_slip", "monthly_income", inc, round(v, -2))
    # bank statement: accurate
    fields["bank_statement"] = {
        "monthly_income": round(inc * (1 + rng.normal(0, 0.03)), -2),
        "existing_emi": round(t["existing_emi"] * (1 + rng.normal(0, 0.04)), -2),
        "bank_history_months": t["bank_history_months"]}
    # credit bureau: accurate
    fields["credit_bureau"] = {"credit_score": int(t["credit_score"] + rng.integers(-4, 5)),
                               "existing_emi": round(t["existing_emi"] * (1 + rng.normal(0, 0.02)), -2)}
    # employer letter
    fields["employer_letter"] = {
        "employment_verified": True,
        "employment_years": round(max(0.0, t["employment_years"] + rng.normal(0, 0.3)), 1),
        "monthly_income": round(inc * (1 + rng.normal(0, 0.02)), -2)}
    fields["kyc_registry"] = {"age": t["age"]}
    # application form: self-reported, sometimes optimistic
    if v > inc * 1.15 and rng.random() < 0.35:   # coordinated fabrication: form mirrors the slip
        f_inc = v * (1 + rng.normal(0, 0.015))
    else:
        f_inc = inc * float(rng.uniform(1.08, 1.35)) if rng.random() < 0.20 else inc * (1 + rng.normal(0, 0.02))
    f_emi = t["existing_emi"] * float(rng.uniform(0.4, 0.8)) if rng.random() < 0.25 else t["existing_emi"]
    f_yrs = t["employment_years"] + float(rng.uniform(1.5, 4)) if rng.random() < 0.20 else t["employment_years"]
    fields["application_form"] = {
        "age": t["age"] + (1 if rng.random() < 0.05 else 0), "employment_status": t["employment_status"],
        "employment_years": round(f_yrs, 1), "monthly_income": round(f_inc, -2),
        "existing_emi": round(f_emi, -2)}
    distort("application_form", "monthly_income", inc, round(f_inc, -2))
    distort("application_form", "existing_emi", t["existing_emi"], round(f_emi, -2))
    distort("application_form", "employment_years", t["employment_years"], round(f_yrs, 1))

    docs = {s: render_document(s, fields[s], name, employer) for s in config.SOURCES if present[s]}
    planted["distortions"] = [d for d in planted["distortions"] if present[d["source"]]]
    if planted["bad_source"] and not present["salary_slip"]:
        planted["bad_source"] = None
    case = {"case_id": f"APP-{idx:05d}", "applicant": name,
            "requested_amount": t["requested_amount"], "tenure_months": t["tenure_months"],
            "documents": docs}
    outcome = "default" if rng.random() < p_default(t) else "repaid"
    hidden = {"outcome": outcome, "truth": {k: v for k, v in t.items()
                                            if k not in ("tenure_months", "requested_amount")}}
    return case, hidden, planted
