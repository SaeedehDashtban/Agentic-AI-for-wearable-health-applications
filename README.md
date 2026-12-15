# Agentic AI for Wearable Health Applications

> **Synthetic data only. Not a medical device.**
> It does not diagnose or prescribe. Every report is a draft that a named clinician must review.

An agentic AI system that analyzes one week of a patient's wearable data and writes a clinician-facing weekly report with flagged anomalies. The data covers heart rate, steps, sleep, EDA, skin temperature and medication intake.

- **Rules decide, the LLM explains.** Deterministic, tested rules detect the anomalies ([ADR 0008](docs/decisions/0008-rule-based-anomaly-detection.md)). The LLM (Google Gemini) only investigates with one read-only tool and writes the narrative.
- **Every claim is checked.** A guardrail checks the narrative against the data before a clinician sees it.
- **Patterns:** built in plain Python on the DeepLearning.AI *Agentic AI* patterns: task decomposition (M1), reflection with external feedback (M2) and bounded tool use (M3).
- **Data source:** the agent reads data only through allowlisted, read-only tools from a local mock of Concordia's Technohealth pipeline, so the real platform can replace the mock later.

**Status:** `v0.2-prototype2` (knowledge base + cited background, `--mode p2`; P1 remains the default). [Release notes](docs/releases/v0.2-prototype2.md) · [architecture v2](docs/architecture/architecture-v2.md) · [knowledge base](docs/architecture/knowledge-base.md) · [P1 vs P2 detection check](eval/reports/p2_detection_check.md) · [code review](docs/reviews/2026-12-14-repo-critical-review.md). Previous: [v0.1-prototype1](docs/releases/v0.1-prototype1.md).

## Quickstart (sandbox + agent)

You need Python ≥ 3.11 in a virtual environment (`python3 -m venv .venv && source .venv/bin/activate`) and Docker running.

```bash
pip install -r requirements.txt && pip install -e .                   # 1. install
docker compose up -d --build                                          # 2. synthetic cohort + read-only mock API on :8000
python -m agent.run --patient P009 --week 2026-W10 --out reports/     # 3. run the agent on one patient-week
python -m agent.review --run-dir reports/<run_id> --decision accepted --reviewer "Dr Name"   # 4. clinician sign-off
```

**What step 3 does**
- It prints a JSON summary and the path of `reports/<run_id>/`. That folder contains:
  - `report.md` and `report.json`, both *draft, pending clinician review*;
  - `run_summary.json`;
  - `trace/`, which holds the audit log, every LLM prompt and reply, and a state checkpoint.
- **LLM choice:** the default LLM is an offline simulator. Use `--llm gemini` for the real model (put `GEMINI_API_KEY` in `.env`, see `.env.example`), or `--llm off` for no LLM at all.
- **Step 4** stores an accepted week in the patient's history (SQLite in `data/memory/`) and indexes it. The first time, this downloads the local embedding model (~64 MB). Without network it only warns; the review itself is never blocked.
- **Without Docker:** add `--local data/synthetic/default` after `python -m sandbox.generator --cohort sandbox/cohorts/default.json`.

## Architecture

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

Design rationale: [agent-graph-v1.md](docs/architecture/agent-graph-v1.md), [architecture-v2.md](docs/architecture/architecture-v2.md), [knowledge-base.md](docs/architecture/knowledge-base.md) and the [ADRs](docs/decisions/).

**Show a run** (e.g. in a presentation): every `python -m agent.run` writes `reports/<run_id>/trace/trace.html`, a self-contained page with the run's timeline, retrievals and LLM calls. For an older run: `python -m agent.trace_view reports/<run_id>`.

## Example output

Excerpt from the report for synthetic patient SYN-0009 (`--llm off`, deterministic narrative):

> > **DRAFT: pending clinician review.** Synthetic data. Draft for clinician review; not a diagnosis or treatment recommendation.
>
> **Weekly report: SYN-0009 (F, 50-59) · Mon 2 Mar – Sun 8 Mar 2026 (UTC)**
> **Attention: 🔴 URGENT REVIEW**
>
> Heart rate averaged 139.8 bpm (max 143 bpm) for 40 minutes while at rest on Mon 2 Mar 10:00–10:40 UTC. 2 consecutive scheduled doses have no intake record (Sat 7 Mar 08:00 to Sat 7 Mar 20:00 UTC). No heart rate and steps data Fri 6 Mar 00:00–10:00 UTC. Week overview: mean resting heart rate 65 bpm, mean 7029 steps/day and mean sleep 7.2 h.
> …
> | # | Type | Severity | When (UTC) | Evidence | Confidence |
> |---|---|---|---|---|---|
> | A1 | High heart rate at rest | 🔴 urgent-review | Mon 2 Mar 10:00–10:40 UTC | 40 one-minute heart-rate samples, mean 139.8 bpm, max 143 bpm. Mean 0.0 steps per minute in the same minutes. Personal resting heart rate this week: 65 bpm. Rule `R-HR-REST-01`. | high |
> | A2 | Missed medication | 🟠 review | Sat 7 Mar 08:00–20:00 UTC | 2 doses scheduled 2026-03-07 08:00, 2026-03-07 20:00 UTC have no taken time; adherence this week 85.7% (12 of 14 doses). Rule `R-MED-01`. *Caveat: Absence of an intake record may mean a logging gap rather than a missed dose.* | high |
> …
> **Questions for the clinician**
> 1. Is anything known about the patient's activity or symptoms on Mon 2 Mar around 10:00–10:40 UTC? *(A1)*
> 2. Were the doses on Sat 7 Mar missed, or taken without being logged? *(A2)*
> 3. Was the Fitbit removed on purpose on Fri 6 Mar? *(DQ1)*

Every number, time and weekday in the narrative is checked against the structured evidence. Each anomaly cites the tool call and the rule (`R-…`) that produced it.

## Knowledge base (Prototype 2, in progress)

Ingestion is implemented; retrieval in the agent graph comes in week 9. Design: [knowledge-base.md](docs/architecture/knowledge-base.md); decisions: ADRs [0018](docs/decisions/0018-chunking-strategy.md) (chunking), [0019](docs/decisions/0019-embedding-model.md) (local `bge-small-en-v1.5` via `fastembed`) and [0020](docs/decisions/0020-vector-store.md) (Chroma behind an interface).

```bash
python -m knowledge.ingest --all              # first run downloads the embedding model (~64 MB)
python -m knowledge.ingest --all --check      # is the index in step with the sources?
python -m knowledge.history backfill          # 4 prior weeks per patient, LLM off, SIMULATED review
python -m knowledge.history show --patient SYN-0009
docker compose up -d vectordb && python -m knowledge.ingest --all --store http   # optional server mode
```

| Collection | Content | Status |
|---|---|---|
| `agent_rules` | Project notes: what each detection rule checks, why it can fire without a problem, what the report shows | 10 notes |
| `platform_docs` | Metric, device and data definitions of the mock Technohealth platform | 6 notes |
| `clinical_guidelines` | Published guidance chosen by the supervisor | empty (open question) |
| `patient_history__<id>` | Per patient: code-generated records of accepted weeks (summary, anomalies, data quality), from the SQLite memory store | 4 prior weeks × 10 synthetic patients, simulated review |

Patient history is only reachable through `HistoryRetriever`, which always filters on the current run's patient and re-checks every result. Only documents listed in a collection's `MANIFEST.toml` are read. Ingestion rejects instruction-like text, patient data in shared collections, and changed files without a version bump. Re-running is idempotent; `LOCK.json` records every hash, plus the embedding model and chunker version.

**Prototype 2 mode** ([ADR 0021](docs/decisions/0021-retrieval-tools-citations-and-modes.md)): `--mode p2` adds cross-domain relations and cited background to the report. Every background sentence cites its source as `[source, section]` (or `[Patient history, week]`), and the guardrail rejects uncited guideline claims. `p1` stays the default, and its reports are fingerprint-tested to be unchanged.

```bash
python -m agent.run --patient P009 --week 2026-W10 --llm off --mode p2 --local data/synthetic/default
python -m agent_eval run --mode p2 --out eval/reports/p2_check.md     # same P/R/F1 as P1 by design
```

## Evaluation results (v0.1 baseline)

Condition A: LLM off, rules plus template narrative. Full report, with per-type tables, error analysis and examples: [eval/reports/prototype1.md](eval/reports/prototype1.md).

| | Development cohort (10 patients) | Stress cohort (8 patients) |
|---|---|---|
| Anomaly precision | 1.00 (9/9) | 1.00 (6/6) |
| Anomaly recall | 1.00 (9/9) | 0.55 (6/11) |
| Anomaly F1 | 1.00 | 0.71 |
| Data-quality precision / recall | 1.00 / 1.00 | 1.00 / 1.00 |
| Decoy false positives | 0 of 7 | 0 of 2 |
| Guardrail violations / unsupported claims in saved reports | 0 / 0 | 0 / 0 |
| Latency per run (p50) | ≈ 0.3 s | ≈ 0.3 s |
| LLM tokens / cost per run | 0 / $0 | 0 / $0 |

**Error analysis.** All 5 stress-cohort misses trace back to detection.
- **Four are below a configured threshold, by design:**
  - a 25-min tachycardia;
  - a 2-night sleep streak;
  - one missed dose;
  - +8 bpm resting heart rate.
- **One is a detector limit (`analyze_cardio`):** an episode around 131 bpm with a 3-minute dip.

**Read with care:**
- The development cohort is the one the rules were written against, so its scores are optimistic.
- The stress cohort is small and hand-made.
- A randomized held-out cohort is still to come.

Reproduce:

```bash
python -m sandbox.generator --cohort sandbox/cohorts/default.json
python -m sandbox.generator --cohort sandbox/cohorts/stress.json
python -m agent_eval run                      # writes eval/reports/prototype1.md and .json
```

## Limitations

- **Synthetic data only.** No real patient has ever been processed. Technohealth's real schema and API were not available, so the sandbox contract ("v0") is our assumption.
- **The evaluation is optimistic.** The same team wrote the generator, its labels and the rules. Gemini conditions (B, C) and the randomized held-out cohort have not been run yet.
- **Thresholds are illustrative,** not clinical criteria. These include 130 bpm at rest for 30 min with dips of ≤ 2 min, 3 short nights, 2 missed doses and +10 bpm resting heart rate. All are in `agent.toml` and need clinical review.
- **The guardrail has no context.** A wrong number that happens to equal another fact in the report passes. Numbers written as words aren't checked. The omission check looks for words, not meaning. Forbidden terms are a regex list.
- **Time:** UTC is treated as the patient's local time (night = 00:00–06:00 UTC). Baselines come from the same week, with no long-term history.
- **LLM:** a single LLM failure switches the rest of the run to the template narrative (conservative by design). The Gemini free tier can be overloaded.
- **Human review** is a command-line step. There is no reviewer UI, queue or notification.
- **Prototype 2:**
  - The background cites our own rule notes and platform definitions; the `clinical_guidelines` collection is empty until the supervisor chooses sources.
  - Uncited guideline claims outside the explanations are detected heuristically (guideline wording or copied text).
  - There is no retrieval score cut-off yet (`min_score = 0`).
  - The 4 history weeks per patient were accepted by a **simulated** review.
  - `relate_findings` found no co-occurring findings in either evaluation cohort.
  - The full P2 evaluation (retrieval metrics, real-model comparison) is still to come.
- `src/agent/` still contains the tutorial-era helpers (`tools/hr_stats.py`, `guardrails/number_check.py`, `evaluation.py`), which only `tutorials/` uses. The agent's guardrail is `report/checks.py`.

## Roadmap

Tentative. Weeks 1, 6 and 12 are fixed; the other weeks may shift after review with the supervisor.

| Week | Focus | Main output |
|------|-------|-------------|
| 1 | State of the art in agentic AI for healthcare; Agent Tutorial I (workflows, reflection) | ✅ Literature review ([state-of-the-art.md](docs/literature/state-of-the-art.md)), ✅ repo skeleton, ✅ tutorials M1–M2 |
| 2 | Technohealth sandbox; Agent Tutorial II (tool use, MCP); AWS agentic architecture patterns | ✅ Sandbox ([design](docs/architecture/sandbox.md)). M3 tool use was applied directly in the agent (`investigate` node: allowlisted tools, typed schemas, budget of 4; see [design §2.6](docs/architecture/agent-graph-v1.md)) rather than as a standalone tutorial; MCP not used yet. AWS patterns: [tutorials/04_aws_patterns](tutorials/04_aws_patterns/) (added week 7) |
| 3 | Agent graph design 1 on one week of sandbox data | ✅ [agent-graph-v1.md](docs/architecture/agent-graph-v1.md) + ADRs 0006–0009 |
| 4 | Agent graph v0: state, nodes, read-only tools | ✅ `src/agent/` end-to-end on one patient-week |
| 5 | Guardrails, disclaimer + human-review step, first evals | ✅ guardrail + review step, ✅ [baseline evaluation](eval/reports/prototype1.md) |
| 6 | **Midterm presentation**: Prototype 1 | Slides + demo |
| 7 | Knowledge base ingestion | ✅ `src/knowledge/ingest/` (+ AWS reference, gap analysis, architecture v2, KB design) |
| 8 | Vector store (Chroma, local) | ✅ `src/knowledge/store/`, patient history |
| 9 | Retrieval-grounded reasoning: Prototype 2 | ✅ `--mode p2`, restricted retrieval tools, cited background; [v0.2](docs/releases/v0.2-prototype2.md) |
| 10 | Evaluation and observability (logging, tracing) | ✅ tracing + run viewer; ⏳ full P2 evaluation (retrieval metrics, Gemini comparison, ablations) |
| 11 | Hardening: Docker, docs, architecture diagrams | `docker-compose.yml`, `docs/architecture/` |
| 12 | **Final presentation** | Slides + demo + final report |

## Repository layout

```
docs/        architecture/, decisions/ (ADRs), literature/, plans/, reviews/, releases/
tutorials/   course-concept reimplementations on the health use case (M1, M2) + AWS patterns (04)
sandbox/     mock Technohealth API + synthetic data generator (cohorts/*.json)
src/agent/   graph, state, nodes, tools, prompts, report + guardrail, run/review CLIs, agent.toml
src/agent_eval/  evaluation harness (python -m agent_eval)
src/knowledge/   knowledge base: loaders, chunker, embedder, vector store, ingest CLI (prototype 2)
data/kb_sources/ knowledge-base sources per collection (MANIFEST.toml + LOCK.json)
eval/        reports/ (committed), runs/ (local traces, not committed)
tests/       pytest suite (offline; pytest -m integration needs the sandbox API / vectordb)
```

## Development

```bash
cp .env.example .env      # only needed for --llm gemini; .env is never committed
ruff check . && pytest    # 300+ tests, offline
pytest -m integration     # against the running sandbox API
python -m agent node analyze_cardio --patient SYN-0001 --local data/synthetic/default   # one node alone
```

## Principles

- **Synthetic data only.** No real or identifiable patient data, ever.
- **Supports clinicians, does not replace them.** Every output carries a disclaimer and needs human review.
- **Least-privilege tools.** Read-only, allowlisted, with input and output schemas.
- **Secrets in `.env` only.** See `.env.example`.
- **Tested offline.** LLM calls can be mocked, so `pytest` needs no network or API key.
