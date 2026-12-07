# TrustChain AI: a self-auditing decision engine

A loan-approval prototype that explains and audits its decisions, then learns from simulated outcomes.
Fully local: no API keys, no logins. Ollama is optional.

## MVP demo

[Watch the 2:54 TrustChain AI walkthrough](https://youtu.be/oH0sC5FEdz8) for the SpectoV National Hackathon AI track (SNH-AI-05).

To try the runnable MVP, follow the local setup below. In **Overview**, click **Run guided demo** to process 750 synthetic loan applications across three rounds. Open **Decisions** to inspect conflicting evidence, then use **Learning** to see how verified outcomes affect source trust. In **Audit chain**, verify the records and simulate tampering. In **New case**, leave income and credit score blank to see how the engine escalates missing evidence for human review.

## Run it
1. Install Python 3.10+.
2. `start.bat` (Windows) or `./start.sh` (Mac/Linux). It creates a virtual environment, installs packages and opens http://localhost:8000.
   Manual: `pip install -r requirements.txt && python run.py`
3. Click **Run guided demo** on the Overview page (about 10 seconds).

### Optional: local LLM with Ollama
Install Ollama, then `ollama pull llama3.2` and keep it running. The app detects it automatically
(set `OLLAMA_MODEL` to use another model). Ollama is used for plain-language explanations (checked so it can
only cite real evidence/rule IDs) and for extracting fields from pasted document text. Without it, built-in
templates and regex extraction are used, and every feature still works.

## What each requirement maps to
| Requirement | Where |
|---|---|
| Evidence used, provenance | `app/evidence.py`; every claim has source, type, timestamp, reliability, SHA-256 hash |
| Evidence graph | `app/graph.py` (networkx), drawn in the decision page |
| Conflict detection | `graph.detect_conflicts`, severity weighted by the two sources' reliability |
| Missing information | `graph.detect_missing` against a weighted required-fields schema |
| Decision engine | `app/engine.py`: hard policy rules + calibrated logistic model + escalation |
| Confidence | model certainty x coverage x conflict discount x source reliability, then isotonic calibration |
| Machine-readable trace | `app/audit.py`; JSON per decision with a SHA-256 hash chain |
| Outcome feedback | `app/feedback.py`: Beta trust updates, calibrator refit, Brier and calibration error |
| Error attribution | counterfactual ablation over all source subsets + evidence-correction test, five failure classes, targeted fixes |

## How learning works
- Source trust is a Beta distribution per source. Verified claims raise alpha, wrong ones raise beta.
  Conflicting values are resolved with weight trust^3, so a distrusted source quietly loses influence.
- A calibrator maps raw confidence to the observed rate of correct decisions.
- Failures are attributed and fixed: conflict weight raised, missing-field weight raised, rule thresholds tightened.
- Re-run any decision from the UI to see how the new knowledge changes its confidence.

## Simulation notes (honest limits)
- Data is synthetic. One source (`salary_slip`) is deliberately unreliable; others inject planted conflicts and gaps.
- Outcomes are revealed by the simulator for every case. In real lending, rejected applicants have no outcome
  (selective labels), so a production version would need reject-inference or randomised exploration.
- Policy-mandated rejections are shown but not scored, since a rule is not a probabilistic judgement.

## Layout
`app/` backend, `static/` dashboard (fonts and charts are bundled, works offline), `data/` SQLite db and model.
API docs: http://localhost:8000/docs
