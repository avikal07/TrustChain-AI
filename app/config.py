"""Central configuration for TrustChain AI."""
import os
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
DATA_DIR = BASE / "data"
DATA_DIR.mkdir(exist_ok=True)
DB_PATH = DATA_DIR / "trustchain.db"
MODEL_PATH = DATA_DIR / "risk_model.json"

# --- Local LLM (Ollama). No API key, no login. Optional: the system works without it.
OLLAMA_URL = os.getenv("OLLAMA_URL", "http://localhost:11434")
OLLAMA_MODEL = os.getenv("OLLAMA_MODEL", "llama3.2")

# --- Evidence sources: prior reliability is the starting mean of each source's Beta distribution
PRIOR_STRENGTH = 8  # pseudo-observations behind each prior
SOURCES = {
    "credit_bureau":    {"type": "third_party",   "prior": 0.95, "label": "Credit bureau"},
    "kyc_registry":     {"type": "third_party",   "prior": 0.95, "label": "KYC registry"},
    "bank_statement":   {"type": "third_party",   "prior": 0.88, "label": "Bank statement"},
    "employer_letter":  {"type": "user_document", "prior": 0.78, "label": "Employer letter"},
    "salary_slip":      {"type": "user_document", "prior": 0.72, "label": "Salary slip"},
    "application_form": {"type": "self_reported", "prior": 0.55, "label": "Application form"},
}

NUMERIC_FIELDS = {"monthly_income", "existing_emi", "credit_score", "age",
                  "employment_years", "bank_history_months"}
FIELD_LABELS = {
    "monthly_income": "Monthly income", "existing_emi": "Existing EMI",
    "credit_score": "Credit score", "age": "Age",
    "employment_years": "Years employed", "employment_status": "Employment type",
    "employment_verified": "Employment verified", "bank_history_months": "Bank history (months)",
}

# --- Required-information schema (weights sum to 1). Used by the missing-information detector.
REQUIRED = {
    "monthly_income": 0.22, "credit_score": 0.25, "existing_emi": 0.14,
    "employment_years": 0.10, "age": 0.09, "employment_verified": 0.12,
    "bank_history_months": 0.08,
}
MANDATORY = ["monthly_income", "credit_score"]  # cannot decide without these

# --- Decision thresholds
THRESH_APPROVE_P = 0.30   # approve only if calibrated P(default) is below this
ESCALATE_BELOW = 0.70     # reported confidence below this -> human review
CALIBRATOR_MIN_SAMPLES = 40

DEFAULT_PARAMS = {"conflict_weight": 1.0, "missing_bump": {}, "rule_buffer": {}}
