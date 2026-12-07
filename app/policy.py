"""Deterministic policy rules. A failed rule is a hard constraint: it blocks approval."""

REQUIRES_VERIFICATION_ABOVE = 1_500_000


def monthly_emi(amount, tenure):
    return amount * (1 + 0.11 * tenure / 12) / tenure


def evaluate(resolved, case, buffers=None):
    buffers = buffers or {}
    v = {k: x["value"] for k, x in resolved.items()}
    amount, tenure = case["requested_amount"], case["tenure_months"]
    inc, cs, age = v.get("monthly_income"), v.get("credit_score"), v.get("age")
    yrs, emi = v.get("employment_years"), v.get("existing_emi")
    rules = []

    def add(rid, name, fields, status, value, limit, margin, detail):
        rules.append({"id": rid, "name": name, "fields": fields, "status": status,
                      "value": value, "limit": limit,
                      "margin": None if margin is None else round(margin, 3), "detail": detail})

    # R1 age
    if age is None:
        add("R1", "Applicant age between 21 and 60", ["age"], "unknown", None, "21-60", None, "age not evidenced")
    else:
        ok = 21 <= age <= 60
        add("R1", "Applicant age between 21 and 60", ["age"], "pass" if ok else "fail", age, "21-60",
            min(age - 21, 60 - age) / 39, f"age {age:.0f}")
    # R2 credit score
    lim = 620 * (1 + buffers.get("R2", 0))
    if cs is None:
        add("R2", "Credit score at least 620", ["credit_score"], "unknown", None, round(lim), None, "no credit report")
    else:
        add("R2", "Credit score at least 620", ["credit_score"], "pass" if cs >= lim else "fail", cs, round(lim),
            (cs - lim) / lim, f"score {cs:.0f} vs {lim:.0f}")
    # R3 debt-to-income
    lim = 0.55 * (1 - buffers.get("R3", 0))
    if inc is None:
        add("R3", "Total EMI / income at most 55%", ["monthly_income", "existing_emi"], "unknown", None, round(lim, 3), None, "income not evidenced")
    else:
        dti = ((emi or 0) + monthly_emi(amount, tenure)) / inc
        add("R3", "Total EMI / income at most 55%", ["monthly_income", "existing_emi"],
            "pass" if dti <= lim else "fail", round(dti, 3), round(lim, 3), (lim - dti) / lim,
            f"DTI {dti:.2f} vs limit {lim:.2f}")
    # R4 loan size
    lim = 10 * (1 - buffers.get("R4", 0))
    if inc is None:
        add("R4", "Loan at most 10x monthly income", ["monthly_income"], "unknown", None, round(lim, 2), None, "income not evidenced")
    else:
        ratio = amount / inc
        add("R4", "Loan at most 10x monthly income", ["monthly_income"], "pass" if ratio <= lim else "fail",
            round(ratio, 2), round(lim, 2), (lim - ratio) / lim, f"{ratio:.1f}x income vs {lim:.1f}x")
    # R5 employment length
    if yrs is None:
        add("R5", "At least 1 year of employment", ["employment_years"], "unknown", None, 1, None, "tenure not evidenced")
    else:
        add("R5", "At least 1 year of employment", ["employment_years"], "pass" if yrs >= 1 else "fail", yrs, 1,
            (yrs - 1) / 3, f"{yrs:.1f} years")
    # R6 employer verification for large loans
    if amount <= REQUIRES_VERIFICATION_ABOVE:
        add("R6", "Employer verification for loans above 1,500,000", ["employment_verified"], "pass", None,
            REQUIRES_VERIFICATION_ABOVE, 1.0, "not applicable at this loan size")
    elif v.get("employment_verified") is True:
        add("R6", "Employer verification for loans above 1,500,000", ["employment_verified"], "pass", True,
            REQUIRES_VERIFICATION_ABOVE, 1.0, "verified by employer letter")
    elif v.get("employment_verified") is False:
        add("R6", "Employer verification for loans above 1,500,000", ["employment_verified"], "fail", False,
            REQUIRES_VERIFICATION_ABOVE, -1.0, "employer denied employment")
    else:
        add("R6", "Employer verification for loans above 1,500,000", ["employment_verified"], "unknown", None,
            REQUIRES_VERIFICATION_ABOVE, None, "no employer verification on file")
    return rules
