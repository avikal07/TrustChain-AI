"""Evidence extraction: document text -> typed, hashed, provenance-tagged evidence objects."""
import hashlib, re
from datetime import datetime, timezone
from . import config, llm

_NUM = r"(?:₹|rs\.?|inr)?\s*([\d,]+(?:\.\d+)?)"
PATTERNS = {
    "monthly_income": r"(?:monthly\s+(?:net\s+)?(?:income|salary)|net\s+salary|average\s+monthly\s+(?:credits?|deposits?)|gross\s+monthly\s+salary)\s*[:=\-]\s*" + _NUM,
    "credit_score": r"(?:credit\s+score|cibil(?:\s+score)?)\s*[:=\-]\s*(\d{3})",
    "existing_emi": r"(?:existing\s+emi|total\s+emi|emi\s+obligations?|monthly\s+obligations?)[^:=\n]*[:=\-]\s*" + _NUM,
    "employment_years": r"(?:years\s+(?:of\s+)?(?:employment|experience|service))\s*[:=\-]\s*([\d.]+)",
    "age": r"\bage\b[^:=\n]*[:=\-]\s*(\d{2})",
    "employment_status": r"employment\s+(?:type|status)\s*[:=\-]\s*(salaried|self[\s-]?employed)",
    "employment_verified": r"employment\s+verified\s*[:=\-]\s*(yes|no)",
    "bank_history_months": r"statement\s+period\s*\(months\)\s*[:=\-]\s*(\d+)",
}


def _parse(field, raw):
    if field in config.NUMERIC_FIELDS:
        return float(raw.replace(",", ""))
    if field == "employment_verified":
        return raw.lower() == "yes"
    if field == "employment_status":
        return "self-employed" if "self" in raw.lower() else "salaried"
    return raw


def extract_claims(text, use_llm=False):
    claims = {}
    for field, pat in PATTERNS.items():
        m = re.search(pat, text, re.IGNORECASE)
        if m:
            try:
                claims[field] = _parse(field, m.group(1))
            except ValueError:
                pass
    method = "rules"
    if use_llm:
        extra = llm.extract_fields(text)
        added = {k: v for k, v in extra.items() if k not in claims and v is not None}
        if added:
            for k, v in added.items():
                claims[k] = (float(v) if k in config.NUMERIC_FIELDS else v)
            method = "rules+ollama"
    return claims, method


def build_evidence(case, use_llm=False):
    """One evidence object per extracted claim, with stable IDs E1..En."""
    ts = case.get("submitted_at") or datetime.now(timezone.utc).isoformat(timespec="seconds")
    evidence, n = [], 0
    for source in config.SOURCES:  # deterministic order
        text = case.get("documents", {}).get(source)
        if not text:
            continue
        claims, method = extract_claims(text, use_llm)
        for field, value in claims.items():
            n += 1
            h = hashlib.sha256(f"{source}|{field}|{value}|{ts}".encode()).hexdigest()
            evidence.append({
                "id": f"E{n}", "field": field, "value": value, "source": source,
                "source_type": config.SOURCES[source]["type"], "timestamp": ts,
                "extraction": method, "hash": h,
            })
    return evidence
