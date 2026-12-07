"""Thin client for a local Ollama server (http://localhost:11434). No API key required.
Everything degrades gracefully: if Ollama is not running, deterministic fallbacks are used."""
import json, re, time
import requests
from . import config

_cache = {"t": 0, "val": None}


def status(force=False):
    if not force and time.time() - _cache["t"] < 8 and _cache["val"]:
        return _cache["val"]
    out = {"available": False, "models": [], "model": None, "url": config.OLLAMA_URL}
    try:
        r = requests.get(f"{config.OLLAMA_URL}/api/tags", timeout=1.5)
        models = [m["name"] for m in r.json().get("models", [])]
        out["models"] = models
        if models:
            want = config.OLLAMA_MODEL
            pick = next((m for m in models if m == want or m.split(":")[0] == want.split(":")[0]), models[0])
            out.update(available=True, model=pick)
    except Exception:
        pass
    _cache.update(t=time.time(), val=out)
    return out


def generate(prompt, system=None, json_mode=False, timeout=120):
    st = status()
    if not st["available"]:
        return None
    body = {"model": st["model"], "prompt": prompt, "stream": False,
            "options": {"temperature": 0.1, "num_predict": 400}}
    if system: body["system"] = system
    if json_mode: body["format"] = "json"
    try:
        r = requests.post(f"{config.OLLAMA_URL}/api/generate", json=body, timeout=timeout)
        return r.json().get("response", "").strip()
    except Exception:
        return None


def extract_fields(text):
    """LLM fallback for claim extraction from messy document text -> dict of fields."""
    prompt = (
        "Extract loan-relevant facts from this document. Return ONLY JSON with any of these keys "
        "that are explicitly stated (omit others): monthly_income (number), existing_emi (number), "
        "credit_score (number), age (number), employment_years (number), "
        "employment_status ('salaried' or 'self-employed'), employment_verified (true/false), "
        "bank_history_months (number). Never guess.\n\nDOCUMENT:\n" + text)
    raw = generate(prompt, json_mode=True, timeout=60)
    if not raw:
        return {}
    try:
        data = json.loads(raw)
        return {k: v for k, v in data.items() if k in config.FIELD_LABELS}
    except Exception:
        return {}


def narrate(facts, allowed_ids):
    """Write a plain-language explanation grounded ONLY in the supplied evidence/rule IDs.
    Returns (text, grounded). The text is rejected if it cites an unknown ID."""
    system = ("You are an audit assistant for a lending decision system. Explain the decision in "
              "under 130 words using ONLY the facts provided. Cite evidence as [E#] and rules as [R#]. "
              "Do not invent numbers or sources. Mention conflicts and missing information.")
    text = generate("FACTS:\n" + facts + "\n\nWrite the explanation.", system=system, timeout=120)
    if not text:
        return None, False
    cited = set(re.findall(r"\b([ER]\d+)\b", text))
    return text, cited.issubset(set(allowed_ids))
