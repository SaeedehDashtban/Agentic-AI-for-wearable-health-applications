# Changelog

All notable changes to this project. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/); versions are git tags. Detailed release notes are in [docs/releases/](docs/releases/).

## [Unreleased]

## [v1.0] - 2026-12-20

Final release of the 12-week project. [Release notes](docs/releases/v1.0.md).

### Changed
- Version 1.0.0 in `pyproject.toml`, `CITATION.cff` and every report's `provenance.agent_version`. The P1 report fingerprints now ignore that version label (like the report timestamp) and were re-recorded, after checking that P1 output itself is unchanged.

### Added
- **Prototype 2 evaluation** ([eval/reports/prototype2.md](eval/reports/prototype2.md)):
  - a retrieval test set of 31 questions written before any run ([eval/kb/](eval/kb/)), with recall@k, MRR, a rejected-week check and an isolation check (`python -m agent_eval retrieval`);
  - a resumable P1-vs-P2 comparison with ablations (`k` = 2/3/5/10, no history; `python -m agent_eval compare --part A|B|repeats`, `--render`);
  - SVG charts in `eval/reports/figures/`.
  - Gemini P1-vs-P2 comparison on 5 paired patients plus 3 runs per mode on SYN-0009 (14 real-model runs): identical detection, P2 first drafts 0 of 5 with a guardrail issue (P1 1 of 5), 22 Gemini citations 100% resolved and relevant, prompt tokens +28%.
- **Demo:** `scripts/demo.sh` runs P1 and P2 on one patient-week, prints the cited background and the retrieval audit, opens the trace viewer, and checks that the flags are identical. Runs offline. Tested by `tests/test_demo_script.py`.
- **Final presentation:** slides (PowerPoint + PDF, 15 slides) in [docs/presentations/](docs/presentations/).
- **Portfolio files:** MIT [LICENSE](LICENSE), [CITATION.cff](CITATION.cff), [CONTRIBUTING.md](CONTRIBUTING.md), this changelog, an architecture overview image and run screenshots in [docs/assets/](docs/assets/).
- `RunContext.retrieval_k` and `use_history` (used by the ablations); `search_guidelines` accepts `k` up to 10.

### Fixed
- LLM wrapper: a dropped, refused or timed-out connection (e.g. after the laptop slept mid-request) is now retried with backoff instead of switching the run to the template narrative. It doesn't put the model in cooldown or trigger a model fallback (ADR 0011 amendment).
- Demo script: works without `pip install -e .` (sets `PYTHONPATH`) and shows the setup log when a step fails.
- Guardrail: an uncited sentence that followed a cited one in the same line was treated as cited. Sentences are now split after a citation, with a regression test.

## [v0.2-prototype2] - 2026-12-14

Prototype 2: knowledge base and cited background. [Release notes](docs/releases/v0.2-prototype2.md).

### Added
- **Knowledge base** (`src/knowledge/`, ADRs 0012, 0018–0020):
  - loaders, a heading-aware chunker and local `bge-small-en-v1.5` embeddings;
  - Chroma behind a `VectorStore` interface;
  - versioned, idempotent ingestion with `LOCK.json`;
  - ingest guards (allowlist, injection scan, patient-data scan);
  - a seed corpus of 10 rule notes and 6 platform definitions.
- **Patient history** (ADR 0013 amended):
  - a SQLite memory store of accepted weeks, with per-patient collections;
  - `HistoryRetriever` with a mandatory patient filter and a post-check;
  - 4 prior synthetic weeks per patient, with a simulated-review backfill.
- **`--mode p2`** (ADR 0021):
  - restricted tools `search_guidelines` and `get_patient_history`;
  - nodes `relate_findings` and `retrieve_context`;
  - report schema 2.0 with cited background;
  - guardrail checks for citations, uncited claims and numbers attributed to sources.
- **Tracing** (ADR 0014): an OpenTelemetry trace per run, `retrieval` audit events, and the `trace/trace.html` run viewer.
- **AWS work:** reference inventory, cross-cutting concerns, gap analysis, architecture v2 (ADRs 0012–0017) and the pattern tutorials in `tutorials/04_aws_patterns/`.
- **P1 report fingerprints**, which prove P1 is unchanged; a README in every folder.

### Fixed
- Review items R1–R13 from the [critical review](docs/reviews/2026-12-14-repo-critical-review.md). They include:
  - history reads audited under the wrong run id;
  - numbers in an explanation attributed to a guideline;
  - P2 output that depended on today's date;
  - a symlink escape;
  - the sandbox image reduced from 706 to 250 MB.

## [v0.1-prototype1] - 2026-12-13

Prototype 1, the week-6 milestone. [Release notes](docs/releases/v0.1-prototype1.md).

### Added
- **A plain-Python agent graph** (ADR 0007) with 15 nodes:
  - scope gate, load, data quality;
  - 5 analyzers and 7 detection rules;
  - bounded LLM investigation (at most 4 read-only tool calls);
  - an LLM narrative with up to 3 guardrail-feedback attempts and a template fallback;
  - the human-review checkpoint.
- **Least-privilege tools:** read-only tool registry with per-node allowlists, typed schemas, budgets and an audit log.
- **Guardrail:** checks schema, disclaimer, numbers, times, dates, weekdays, forbidden terms, question form and omissions.
- **Commands:** `python -m agent.run`, `python -m agent.review` and `python -m agent_eval run`. Config in `agent.toml`; prompts versioned and SHA-256 locked.
- **Technohealth sandbox:**
  - a synthetic cohort generator with 9 anomaly types and 3 decoys;
  - a read-only FastAPI mock;
  - Docker Compose.
- **Gemini client wrapper** with retries, model fallback and a mock backend.
- **Literature review**, tutorials M1–M2, agent-graph design v1, and ADRs 0005–0011.
- **Baseline evaluation** with the LLM off:
  - development cohort: F1 1.00;
  - stress cohort: F1 0.71;
  - 0 decoy false positives.

[Unreleased]: https://github.com/SaeedehDashtban/Agentic-AI-for-wearable-health-applications/compare/v1.0...HEAD
[v1.0]: https://github.com/SaeedehDashtban/Agentic-AI-for-wearable-health-applications/compare/v0.2-prototype2...v1.0
[v0.2-prototype2]: https://github.com/SaeedehDashtban/Agentic-AI-for-wearable-health-applications/compare/v0.1-prototype1...v0.2-prototype2
[v0.1-prototype1]: https://github.com/SaeedehDashtban/Agentic-AI-for-wearable-health-applications/releases/tag/v0.1-prototype1
