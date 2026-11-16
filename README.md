# Agentic AI for Wearable Health Applications

> **Synthetic data only. Not a medical device.**
> This project uses synthetic data only. It does not diagnose or prescribe. Every output is meant for review by a qualified clinician.

An agentic AI system that analyzes one week of a patient's wearable health data (heart rate, activity, sleep) and writes a clinician-facing weekly summary with flagged anomalies. It is built in plain Python on agentic design patterns: task decomposition, reflection and tool use. The agent reads data only through read-only, allowlisted tools from a local mock of Concordia's Technohealth pipeline (ingest → standardize → analyze), so the real platform can replace the mock later. A second prototype grounds the agent's reasoning in a knowledge base through a vector store.

**Status: Week 1**: literature review done ([state of the art](docs/literature/state-of-the-art.md)); Agent Tutorial I done ([M1 workflows](tutorials/01_m1_agentic_workflows/), [M2 reflection](tutorials/02_m2_reflection/)).

## Roadmap

Tentative. Weeks 1, 6 and 12 are fixed; the other weeks may shift after review with the supervisor.

| Week | Focus | Main output |
|------|-------|-------------|
| 1 | State of the art in agentic AI for healthcare; Agent Tutorial I (workflows, reflection) | ✅ Literature review ([state-of-the-art.md](docs/literature/state-of-the-art.md)), ✅ repo skeleton, ✅ tutorials M1–M2 |
| 2 | Agent Tutorial II (tool use, MCP); AWS agentic architecture patterns | Tutorials M3 + AWS notes |
| 3 | Mock Technohealth sandbox + synthetic wearable data generator | `sandbox/`, `data/synthetic/` |
| 4 | Agent graph v0: state, nodes, read-only tools | `src/agent/` end-to-end on one patient-week |
| 5 | Guardrails, disclaimer + human-review step, first evals | `src/agent/guardrails/`, `eval/` |
| 6 | **Midterm presentation**: Prototype 1 | Slides + demo |
| 7 | Knowledge base ingestion | `src/knowledge/ingest/` |
| 8 | Vector store (Chroma, local) | `src/knowledge/store/` |
| 9 | Retrieval-grounded reasoning: Prototype 2 | `src/knowledge/retrieval/` wired into the agent |
| 10 | Evaluation and observability (logging, tracing) | Eval reports |
| 11 | Hardening: Docker, docs, architecture diagrams | `docker-compose.yml`, `docs/architecture/` |
| 12 | **Final presentation** | Slides + demo + final report |

## Repository layout

```
docs/        literature/, architecture/, decisions/ (ADRs), presentations/
tutorials/   course-concept reimplementations on the health use case
sandbox/     mock Technohealth services + synthetic data generator
src/agent/   agent graph, state, nodes, tools, prompts, guardrails
src/knowledge/  ingest, store, retrieval (prototype 2)
data/synthetic/ generated synthetic data only
eval/        cases, metrics, reports
tests/       pytest suite (runs offline)
```

## Setup (macOS)

Requires Python 3.11 or newer (`python3 --version`).

```bash
git clone <repo-url>
cd Agentic-AI-for-wearable-health-applications

python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
pip install -r requirements.txt

cp .env.example .env      # fill in values locally; .env is never committed

ruff check .
pytest
```

## Principles

- **Synthetic data only.** No real or identifiable patient data, ever.
- **Supports clinicians, does not replace them.** Every output carries a disclaimer and needs human review.
- **Least-privilege tools.** Read-only, allowlisted, with input and output schemas.
- **Secrets in `.env` only.** See `.env.example`.
- **Tested offline.** LLM calls can be mocked, so `pytest` needs no network or API key.
