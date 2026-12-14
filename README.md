# Agentic AI for Wearable Health Applications

> **Synthetic data only. Not a medical device.**
> This project uses synthetic data only. It does not diagnose or prescribe. Every output is meant for review by a qualified clinician.

An agentic AI system that analyzes one week of a patient's wearable health data (heart rate, activity, sleep) and writes a clinician-facing weekly summary with flagged anomalies. It is built in plain Python on agentic design patterns: task decomposition, reflection and tool use. The agent reads data only through read-only, allowlisted tools from a local mock of Concordia's Technohealth pipeline (ingest → standardize → analyze), so the real platform can replace the mock later. A second prototype grounds the agent's reasoning in a knowledge base through a vector store.

**Status: Week 4–5**: Prototype 1 runs end to end (see [Run the agent](#run-the-agent)): rule-based detection, bounded LLM tool use, guardrail with reflection retries, template fallback and a human-review checkpoint ([design](docs/architecture/agent-graph-v1.md), ADRs 0006–0011). Week 2: local Technohealth sandbox ([design](docs/architecture/sandbox.md): synthetic generator with labelled anomalies, read-only mock API, docker-compose). Week 1: [literature review](docs/literature/state-of-the-art.md), tutorials [M1](tutorials/01_m1_agentic_workflows/) and [M2](tutorials/02_m2_reflection/).

## Roadmap

Tentative. Weeks 1, 6 and 12 are fixed; the other weeks may shift after review with the supervisor.

| Week | Focus | Main output |
|------|-------|-------------|
| 1 | State of the art in agentic AI for healthcare; Agent Tutorial I (workflows, reflection) | ✅ Literature review ([state-of-the-art.md](docs/literature/state-of-the-art.md)), ✅ repo skeleton, ✅ tutorials M1–M2 |
| 2 | Technohealth sandbox; Agent Tutorial II (tool use, MCP); AWS agentic architecture patterns | ✅ Sandbox ([design](docs/architecture/sandbox.md)), tutorials M3 + AWS notes |
| 3 | Agent graph design 1 on one week of sandbox data | ✅ [agent-graph-v1.md](docs/architecture/agent-graph-v1.md) + ADRs 0006–0009 |
| 4 | Agent graph v0: state, nodes, read-only tools | ✅ `src/agent/` end-to-end on one patient-week |
| 5 | Guardrails, disclaimer + human-review step, first evals | ✅ guardrail + review step; evals pending |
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

## Sandbox (synthetic data only)

```bash
python -m sandbox.generator --cohort sandbox/cohorts/default.json   # 10 synthetic patients x 7 days
uvicorn sandbox.api.main:app --reload                               # http://localhost:8000/docs
docker compose up --build                                           # same, in Docker
```

See [docs/architecture/sandbox.md](docs/architecture/sandbox.md).

## Run the agent

```bash
pip install -e .                                   # once
docker compose up -d                               # sandbox API (or add --local data/synthetic/default)

python -m agent.run --patient P001 --week 2026-W10 --out reports/              # simulated LLM (default)
python -m agent.run --patient P009 --week 2026-W10 --out reports/ --llm gemini # real Gemini (key in .env)
python -m agent.run --patient P009 --week 2026-W10 --out reports/ --llm off    # no LLM: template narrative

python -m agent.review --run-dir reports/<run_id> --decision accepted --reviewer "Dr Name"
```

Each run writes `reports/<run_id>/report.json`, `report.md`, `run_summary.json` and `trace/` (audit log, every LLM prompt and reply, state checkpoint). Reports stay *draft, pending clinician review* until `agent.review` records a named reviewer's decision. Model, temperature, limits and every threshold are in [`src/agent/agent.toml`](src/agent/agent.toml) (`--config` to use another file). If the data API is down the run fails cleanly (exit 2); if the LLM is down or the key is missing, the run continues with a deterministic template narrative ([ADR 0011](docs/decisions/0011-run-cli-config-and-graceful-degradation.md)).

## Principles

- **Synthetic data only.** No real or identifiable patient data, ever.
- **Supports clinicians, does not replace them.** Every output carries a disclaimer and needs human review.
- **Least-privilege tools.** Read-only, allowlisted, with input and output schemas.
- **Secrets in `.env` only.** See `.env.example`.
- **Tested offline.** LLM calls can be mocked, so `pytest` needs no network or API key.
