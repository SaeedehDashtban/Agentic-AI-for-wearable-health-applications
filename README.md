# Agentic AI for Wearable Health Applications

[![CI](https://github.com/SaeedehDashtban/Agentic-AI-for-wearable-health-applications/actions/workflows/ci.yml/badge.svg)](https://github.com/SaeedehDashtban/Agentic-AI-for-wearable-health-applications/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
[![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-blue.svg)](pyproject.toml)
![Synthetic data only](https://img.shields.io/badge/data-synthetic%20only-orange.svg)

> [!WARNING]
> **Not a medical device. Synthetic data only.**
> This is a research prototype. It does not diagnose, prescribe or give treatment advice, and it has never processed real patient data. Every report it writes is a draft that a named clinician must review. Its thresholds are illustrative and have not been clinically validated.

**An agent that turns one week of wearable data into a weekly report a clinician can check, with every claim traceable to the data or a cited source.**

Clinicians who follow patients remotely get a week of heart rate, steps, sleep, EDA, skin temperature and medication logs, and need to know quickly what deserves attention. This project builds an agentic AI system for that job on a local mock of Concordia's **Technohealth** platform:
- **Deterministic rules decide** what is flagged.
- **An LLM (Google Gemini)** investigates with read-only tools and writes the narrative.
- **A guardrail** checks every number, time and term against the evidence before anyone sees it.
- **In Prototype 2,** a knowledge base adds background in which every sentence cites its source, along with the patient's earlier reviewed weeks.

It is written in plain Python on the DeepLearning.AI *Agentic AI* patterns (task decomposition, reflection with external feedback, bounded tool use) and the AWS guidance for governing agentic AI. Every step is traced, every tool is least-privilege, and the whole test suite runs offline.

<p align="center"><img src="docs/assets/architecture.svg" alt="Architecture overview: Technohealth mock feeds the agent graph (load, rules, LLM investigation, P2 retrieval, LLM narrative, guardrail loop), which produces a draft report for a named clinician; accepted weeks feed the knowledge base; every run is traced." width="520"></p>

## See it run

| Prototype 2 report: flags, evidence and cited background | Trace viewer: every node, tool call and retrieval |
|---|---|
| [![P2 report for synthetic patient SYN-0009](docs/assets/screenshot-p2-report.png)](docs/assets/screenshot-p2-report.png) | [![Trace viewer for the same run](docs/assets/screenshot-trace-viewer.png)](docs/assets/screenshot-trace-viewer.png) |

Both are from `bash scripts/demo.sh` (synthetic patient SYN-0009, week 2026-W10, LLM off).

## Quickstart

You need Python ≥ 3.11. Docker is optional.

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt && pip install -e .
bash scripts/demo.sh --setup     # generate the synthetic cohort, build the index, run P1 and P2, open the report and trace
```

The demo needs no API key and no network after the first run (which downloads the ~64 MB local embedding model). It runs in four steps; press Enter between them:
1. **P1 run:** shows the flags.
2. **P2 run:** shows the same week's cited background.
3. **Trace:** the retrieval audit, then the trace viewer.
4. **Comparison:** a P1-vs-P2 table, with a check that the flags are identical.

Options: `--patient`, `--week`, `--llm off|mock`, `--review` (sign the report), `--no-pause`, `--no-open`.

<details>
<summary><b>Run the agent yourself</b> (mock API in Docker, real Gemini, clinician sign-off)</summary>

```bash
docker compose up -d --build                                         # synthetic cohort + read-only mock API on :8000
python -m agent.run --patient P009 --week 2026-W10 --out reports/    # P1 (default); add --mode p2 for cited background
python -m agent.review --run-dir reports/<run_id> --decision accepted --reviewer "Dr Name"   # named clinician sign-off
```

- `agent.run` prints a JSON summary and writes `reports/<run_id>/`:
  - `report.md` and `report.json`, both *draft, pending clinician review*;
  - `run_summary.json`;
  - `trace/`: audit log, spans, every LLM prompt and reply, and the `trace.html` viewer.
- **LLM:** the default is an offline simulator. `--llm gemini` uses the real model (`GEMINI_API_KEY` in `.env`, see `.env.example`); `--llm off` uses a template narrative.
- **Without Docker:** add `--local data/synthetic/default` after `python -m sandbox.generator --cohort sandbox/cohorts/default.json`.
- **`agent.review`** stores an accepted week in the patient's history (`data/memory/`), so P2 can cite it later. It also supports `accepted_with_edits` (edits are re-checked by the guardrail) and `rejected`.
</details>

## Results

All numbers are from [eval/reports/](eval/reports/), on synthetic cohorts: 10 development patients and 8 hand-made, near-threshold "stress" patients. Detection is the same in P1 and P2 by design; P2 adds cited evidence.

| | Prototype 1 | Prototype 2 |
|---|---|---|
| Anomaly precision / recall / F1, development | 1.00 / 1.00 / 1.00 | 1.00 / 1.00 / 1.00 |
| Anomaly precision / recall / F1, stress | 1.00 / 0.55 / 0.71 | 1.00 / 0.55 / 0.71 |
| Decoy false positives (normal events that look abnormal) | 0 | 0 |
| Guardrail violations in saved reports | 0 | 0 |
| Citations that resolve to a real chunk / are relevant | n/a | 100% / 100% |
| Knowledge-base retrieval, 26 answerable questions | n/a | recall@5 1.00, MRR 0.93 |
| Other patients' history ever retrieved | n/a | never (isolation check passes) |
| Tool calls per run, development (LLM off) | 8.4 | 10.7 |
| Real model (Gemini), 5 paired patients: first drafts with a guardrail issue / issues in saved reports | 1 of 5 / 0 | 0 of 5 / 0 |
| Gemini citations that resolve / are relevant | n/a | 22 citations, 100% / 100% |
| Gemini prompt tokens per run | 9.4k | 12.0k (+28%) |

**Read with care:**
- The same team wrote the generator, its labels and the rules, so development scores are optimistic.
- All 5 stress-cohort misses are near-threshold events (4 by design, 1 detector limit).
- The P2 background cites our own rule notes and platform definitions. Clinical guideline sources are still to be chosen with the supervisor.

Details:
- [prototype1.md](eval/reports/prototype1.md): baseline, error analysis;
- [prototype2.md](eval/reports/prototype2.md): retrieval metrics, P1 vs P2, ablations over `k` and history;
- [p2_detection_check.md](eval/reports/p2_detection_check.md).

## How it works

| Layer | Where | What it guarantees |
|---|---|---|
| Tools | `src/agent/tools/` | Read-only, allowlisted per node, typed inputs and outputs, call budgets, an audit log that never stores returned data. The LLM's only tool reads the week already in memory and cannot reach another patient or week |
| Nodes | `src/agent/nodes/` | Pure `(state, ctx) -> updates`. The runner rejects writes a node has not declared. A crashing node ends the run cleanly, with a trace. Thresholds live in [`agent.toml`](src/agent/agent.toml) |
| Prompts | `src/agent/prompts/templates/` | Versioned `*.vN.prompt` files, locked by SHA-256 (`LOCK.json`) |
| Guardrail | `src/agent/report/checks.py` | Schema, disclaimer and citations (structural, so a failure fails the run); numbers, times, dates, weekdays, forbidden diagnosis or treatment terms, question form and omissions (narrative, so the writer retries) |
| Human review | `src/agent/review.py` | Signs only the report the guardrail passed. Reviewer edits are re-checked and logged |
| Evaluation | `src/agent_eval/` | Precision, recall and F1 against generator labels, factuality, latency, tokens, and error analysis by node; `--mode p1\|p2` |
| Knowledge base | `src/knowledge/` | Allowlisted, version-locked corpus (Chroma, local embeddings). Patient history is per patient and only reachable through `HistoryRetriever`, which always filters on the run's patient. In P2 every background sentence cites its source, and the guardrail rejects uncited claims |
| Tracing | `src/agent/tracing.py`, `trace_view.py` | One OpenTelemetry trace per run (nodes, tools, retrievals with chunk ids and scores, LLM tokens and latency) plus a `retrieval` audit event per lookup (who, what, which collection). `trace/trace.html` shows it |

<details>
<summary><b>Full agent graph</b> (every node and route)</summary>

```mermaid
flowchart LR
    subgraph TH["Technohealth (local mock, read-only)"]
        API[(Mock API<br/>synthetic cohort)]
    end
    subgraph KB["Knowledge base (src/knowledge)"]
        SH[("shared collections<br/>agent_rules · platform_docs<br/>clinical_guidelines (empty)")]
        PH[("patient_history__&lt;id&gt;<br/>accepted weeks only")]
    end
    subgraph AG["Agent graph (plain Python, src/agent/graph.py)"]
        SG[scope_gate] --> LD[load_patient_week] --> DQ[assess_data_quality]
        DQ -->|core data usable| AN["analyzers<br/>cardio · activity · sleep<br/>physiology · medication"]
        DQ -->|no usable core data| AS
        AN --> DET["detect_anomalies<br/>7 rules, thresholds in agent.toml"]
        DET -->|LLM on and something to explain| INV["investigate (LLM)<br/>at most 4 get_signal_window calls"]
        DET --> P2
        INV --> P2
        subgraph P2["mode p2 only (ADR 0021)"]
            RF["relate_findings<br/>co-occurring findings"] --> RC["retrieve_context<br/>rule notes · guidelines · history"]
        end
        P2 --> AS[assemble_report]
        DET -.->|"mode p1"| AS
        AS --> WN["write_narrative (LLM)<br/>P2: cites [source, section]"]
        WN --> GC{"guardrail_check<br/>+ P2: uncited claims, citations"}
        GC -->|"narrative issue and attempts < 3<br/>(issues fed back to the writer)"| WN
        GC -->|LLM down or attempts used up| FB["fallback_narrative<br/>(template)"]
        FB --> GC
        GC -->|structural issue| FAIL([failed])
        GC -->|pass| HR[["human_review<br/>checkpoint: report + trace"]]
    end
    API -- "allowlisted GET tools<br/>(ToolRegistry, audit log)" --> LD
    SH -- "search_guidelines<br/>(restricted tool)" --> RC
    PH -- "get_patient_history<br/>(this patient only)" --> RC
    HR -.-> REV["python -m agent.review<br/>a named clinician decides"]
    REV -.->|accepted weeks| PH
    AG -.-> TR["trace/: audit.jsonl · spans.jsonl<br/>trace.html viewer"]
```
</details>

Design rationale:
- [agent-graph-v1.md](docs/architecture/agent-graph-v1.md);
- [architecture-v2.md](docs/architecture/architecture-v2.md), mapped to the AWS reference ([gap analysis](docs/architecture/aws-gap-analysis.md));
- [knowledge-base.md](docs/architecture/knowledge-base.md);
- 17 short ADRs in [docs/decisions/](docs/decisions/).

### Knowledge base (Prototype 2)

| Collection | Content | Status |
|---|---|---|
| `agent_rules` | Project notes: what each detection rule checks, why it can fire without a problem | 10 notes |
| `platform_docs` | Metric, device and data definitions of the mock Technohealth platform | 6 notes |
| `clinical_guidelines` | Published guidance chosen by the supervisor | empty (open question) |
| `patient_history__<id>` | Per patient: code-generated records of accepted weeks | 4 prior weeks × 10 synthetic patients, simulated review |

- **Retrieval:**
  - local embeddings (`bge-small-en-v1.5`) and Chroma;
  - only allowlisted, version-locked documents are ingested;
  - ingestion rejects instruction-like text and patient data in shared collections.
- **Patient history** is reachable only through `HistoryRetriever`, which always filters on the current run's patient and re-checks every result.
- **Citations:** in P2 every background sentence cites `[source, section]` or `[Patient history, week]`, and the guardrail rejects uncited claims.
- **Decisions:** ADRs [0018](docs/decisions/0018-chunking-strategy.md)–[0021](docs/decisions/0021-retrieval-tools-citations-and-modes.md).

```bash
python -m knowledge.ingest --all              # build or update the index (--check: is it in step?)
python -m knowledge.history backfill          # 4 prior weeks per patient, LLM off, SIMULATED review
python -m agent.run --patient P009 --week 2026-W10 --llm off --mode p2 --local data/synthetic/default
```

## Limitations

- **Synthetic data only.** No real patient has ever been processed. Technohealth's real schema and API were not available, so the sandbox contract ("v0") is our assumption.
- **The evaluation is optimistic.** The same team wrote the generator, its labels and the rules. The Gemini comparison is small (5 patients, 14 runs; repeats for one patient only) and the randomized held-out cohort has not been run yet.
- **Thresholds are illustrative,** not clinical criteria. These include 130 bpm at rest for 30 min with dips of ≤ 2 min, 3 short nights, 2 missed doses and +10 bpm resting heart rate. All are in `agent.toml` and need clinical review.
- **The guardrail has no context.** A wrong number that happens to equal another fact in the report passes. Numbers written as words aren't checked. The omission check looks for words, not meaning. Forbidden terms are a regex list.
- **Time:** UTC is treated as the patient's local time (night = 00:00–06:00 UTC). Baselines come from the same week, with no long-term history.
- **LLM:** a single LLM failure switches the rest of the run to the template narrative (conservative by design). Rate limits, overload and dropped connections are retried first. The Gemini free tier can be overloaded or out of quota for the day.
- **Human review** is a command-line step. There is no reviewer UI, queue or notification.
- **Prototype 2:**
  - The background cites our own rule notes and platform definitions; the `clinical_guidelines` collection is empty until the supervisor chooses sources.
  - Uncited guideline claims outside the explanations are detected heuristically (guideline wording or copied text).
  - There is no retrieval score cut-off yet (`min_score = 0`).
  - The 4 history weeks per patient were accepted by a **simulated** review.
  - `relate_findings` found no co-occurring findings in either evaluation cohort.
  - The real-model (Gemini) comparison covers 5 patients over three days and two pricing tiers, so its run times are not comparable; only tokens and text quality are.
- `src/agent/` still contains the tutorial-era helpers (`tools/hr_stats.py`, `guardrails/number_check.py`, `evaluation.py`), which only `tutorials/` uses. The agent's guardrail is `report/checks.py`.

## Roadmap

All 12 weeks of the project plan. ✅ done · ⏳ in progress.

| Week | Focus | Output |
|------|-------|--------|
| 1 | State of the art; Agent Tutorial I (workflows, reflection) | ✅ [Literature review](docs/literature/state-of-the-art.md), repo skeleton, [tutorials M1–M2](tutorials/) |
| 2 | Technohealth sandbox; Agent Tutorial II (tool use); AWS patterns | ✅ [Sandbox](docs/architecture/sandbox.md); M3 tool use applied in the agent's `investigate` node; [AWS pattern tutorials](tutorials/04_aws_patterns/) (added week 7). MCP not used |
| 3 | Agent graph design | ✅ [agent-graph-v1.md](docs/architecture/agent-graph-v1.md), ADRs 0006–0009 |
| 4 | Agent graph v0: state, nodes, read-only tools | ✅ `src/agent/` end to end on one patient-week |
| 5 | Guardrails, human review, first evaluation | ✅ guardrail + review step, [baseline evaluation](eval/reports/prototype1.md) |
| 6 | **Midterm**: Prototype 1 | ✅ [v0.1-prototype1](docs/releases/v0.1-prototype1.md) |
| 7 | Knowledge-base ingestion | ✅ `src/knowledge/ingest/`, [AWS reference](docs/architecture/aws-reference.md), [architecture v2](docs/architecture/architecture-v2.md) |
| 8 | Vector store and patient history | ✅ Chroma store, per-patient history with access control |
| 9 | Retrieval-grounded reasoning: Prototype 2 | ✅ `--mode p2`, cited background; [v0.2-prototype2](docs/releases/v0.2-prototype2.md) |
| 10 | Evaluation and observability | ✅ tracing + run viewer, retrieval metrics, P1-vs-P2 ablations, [Gemini comparison](eval/reports/prototype2.md) |
| 11 | Hardening and documentation | ✅ Docker images, a README per folder, [demo script](scripts/demo.sh), licence, contributing guide, [changelog](CHANGELOG.md) |
| 12 | **Final presentation** | ⏳ [deck outline](docs/presentations/final-deck-outline.md) and [Q&A rehearsal](docs/presentations/qa-rehearsal-p2.md) ready; slides: [docs/presentations/](docs/presentations/) |

## Project structure

```
src/agent/        agent graph, state, nodes, read-only tools, prompts, report + guardrail, run/review CLIs, agent.toml
src/knowledge/    knowledge base: loaders, chunker, embedder, vector store, ingest + history CLIs (Prototype 2)
src/agent_eval/   evaluation harness: detection P/R/F1, retrieval recall@k/MRR, P1-vs-P2 comparison
sandbox/          mock Technohealth API (FastAPI, read-only) + synthetic cohort generator
data/kb_sources/  knowledge-base sources per collection (MANIFEST.toml + LOCK.json)
eval/             retrieval test set, evaluation reports and figures
scripts/demo.sh   offline end-to-end demo
tutorials/        course-concept reimplementations (M1, M2) + AWS pattern tutorials
docs/             architecture/, decisions/ (ADRs), literature/, presentations/, releases/, reviews/, assets/
tests/            pytest suite, offline (pytest -m integration needs the Docker services)
```

## Development

```bash
cp .env.example .env      # only needed for --llm gemini; .env is never committed
ruff check . && pytest    # ~520 tests, offline, no API key
pytest -m integration     # against `docker compose up -d`
```

See [CONTRIBUTING.md](CONTRIBUTING.md) for the ground rules (synthetic data only, read-only tools, mockable LLM calls, ADRs for decisions) and [CHANGELOG.md](CHANGELOG.md) for what changed in each release.

## How to cite

If you use this work, please cite it with the metadata in [CITATION.cff](CITATION.cff); GitHub's **"Cite this repository"** button gives APA and BibTeX:

```bibtex
@software{dashtban_agentic_wearable_health,
  author  = {Dashtban, Saeideh},
  title   = {Agentic AI for Wearable Health Applications},
  year    = {2026},
  url     = {https://github.com/SaeedehDashtban/Agentic-AI-for-wearable-health-applications},
  license = {MIT}
}
```

## Acknowledgements

- This project was carried out at **Concordia University** under the supervision of **Dr Paula Lago**, MEng ECE.
- It builds on the lab's **Technohealth** framework for reproducible research with heterogeneous wearable data. The agent runs against a local mock of Technohealth, not the platform itself.
- Agent patterns follow the DeepLearning.AI *Agentic AI* course (Andrew Ng). They are reimplemented on this use case; no course lab code is included.
- The architecture is compared against AWS Prescriptive Guidance, *Govern and architect agentic AI*.

## License and notice

Code is released under the [MIT License](LICENSE).

**Not a medical device.** This software is provided for research and education only. It has not been evaluated or cleared by any regulator, must not be used for clinical decisions, and has only ever processed synthetic data generated by this repository.
