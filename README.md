# TrustChain AI

TrustChain AI is a self-auditing decision engine demonstrated with synthetic loan applications. It explains which evidence informed a decision, flags missing or conflicting claims, and learns from simulated outcomes.

**[Open the live MVP on Render](https://trustchain-ai-nwhc.onrender.com/)**

SpectoV National Hackathon 2026 · AI Track · SNH-AI-05

## Explore the live MVP

1. In **Overview**, select **Run guided demo** to process 750 synthetic applications in three rounds.
2. In **Decisions**, open a case to inspect its evidence graph, source provenance, confidence score, and policy checks.
3. In **Learning**, see how verified claims change source reliability and how outcome feedback calibrates confidence.
4. In **Audit chain**, verify the decision records or simulate a change to see the verifier flag it.
5. In **New case**, enter a synthetic application with missing income or credit score to see it escalated for human review.

The hosted demo shares its state across visitors. Running the guided demo replaces the current demo records. Use synthetic inputs only. The free Render service may take about a minute to wake after inactivity, and its SQLite state can reset when the instance restarts.

## How it works

| Stage | Implementation |
| --- | --- |
| Evidence | Extracts claims and records their source, timestamp, reliability, and SHA-256 hash. A NetworkX graph captures relationships and identifies conflicts and missing fields. |
| Decision | Combines lending policy rules with a calibrated logistic regression model. Applications are approved, rejected, or escalated for human review. |
| Confidence | Adjusts decision confidence for evidence coverage, source reliability, and conflicts. Isotonic calibration uses feedback to align confidence with observed correctness. |
| Audit | Stores a machine-readable trace in a SHA-256 hash chain. The verifier checks both the record contents and the links between records. |
| Outcome feedback | Updates source reliability and tests whether removing or correcting evidence would change a failed decision. |

The stack uses Python, FastAPI, Uvicorn, NumPy, scikit-learn, NetworkX, and SQLite. The dashboard uses HTML, CSS, and JavaScript with bundled chart and graph libraries.

## Run locally

Install Python 3.10 or later, then clone the repository.

```sh
git clone https://github.com/avikal07/TrustChain-AI.git
cd TrustChain-AI
```

- **Windows PowerShell** — run `\.\start.bat`.
- **macOS or Linux** — run `bash start.sh`.

The launcher installs dependencies in a virtual environment and starts the dashboard at [localhost:8000](http://localhost:8000/). Interactive API documentation is available at [localhost:8000/docs](http://localhost:8000/docs).

### Optional local language model

For text extraction and plain-language explanations, run Ollama locally and download the default model with `ollama pull llama3.2`. Set `OLLAMA_MODEL` to select a different model. TrustChain uses built-in extraction and explanation templates when Ollama is unavailable.

## Repository layout

| Path | What it contains |
| --- | --- |
| [`app/`](app/) | FastAPI routes, evidence graph, risk model, decision rules, audit verification, and simulation |
| [`static/`](static/) | Dashboard and bundled frontend assets |
| [`run.py`](run.py) | Local application launcher |
| `data/` | SQLite database and trained model generated locally at startup |

## Evaluation scope

The simulator generates all applicant data and outcomes and deliberately introduces unreliable sources, conflicts, and missing fields. It reveals outcomes even for rejected applications, which makes feedback measurable across scenarios. These results describe prototype behavior on synthetic data. Policy-mandated rejections are excluded from the automatic decision accuracy metric.
