# Critical review of the whole repository before v0.2-prototype2 (2026-12-14)

**Scope:** the whole repository at `f1a143c` (4 commits ahead of `origin/main`), with the focus on the knowledge base, patient history and the P2 graph (+8,951 lines since v0.1).

**Method:** the lenses of the v0.1 review: correctness, the CLAUDE.md non-negotiables, failure modes, safety and privacy, evaluation validity. Added for this release: secrets in history, real data, CI, a fresh-clone quickstart, folder READMEs, up-to-date diagrams.

**Severity:** 🔴 must-fix before tagging · 🟠 should-fix or document · 🟡 low.

## Release checks

| Check | Result | Evidence |
|---|---|---|
| No secrets in git history | ✅ | 17 commits scanned for key patterns and private keys: none. Every historical `GEMINI_API_KEY=` value is the placeholder. `.env` never committed (regex scan; no gitleaks installed) |
| No private files ever committed | ✅ | `papers/`, `CLAUDE.md`, `PROGRESS.md`, `.env`, memory, index, generated cohorts, reports: none in any commit |
| No real data | ✅ | Tracked data: one synthetic sample patient, project-authored notes, evaluation reports. No emails, phone numbers or non-`SYN-####` ids |
| CI green | ⚠️ not verified for the 4 local commits | Last pushed commit passed CI. Local CI replica passed `ruff`, then Docker Desktop crashed during `pytest` (host disk 99% full). 496 tests pass locally |
| Fresh-clone quickstart | ⚠️ partly | Step 2 ✅ from a fresh clone. Steps 1, 3 and 4 interrupted by the same Docker crash |
| README in every folder | ❌ | 46 tracked folders without one (R2) |
| Diagrams up to date | ❌ | R1 |

## Findings

| # | Finding | Sev. | Evidence | Action |
|---|---|---|---|---|
| R1 | The README diagram shows the P1 graph only. The status line says v0.1; roadmap weeks 7–9 are unmarked; limitations omit P2. `knowledge-base.md` §9 shows unbuilt parts (glossary, hybrid search, `search_knowledge`) and omits `relate_findings`. `architecture-v2.md` §2 doesn't mark planned vs built | 🔴 | README; KB §9; arch-v2 §2 | Redraw and update |
| R2 | 46 tracked folders have no README | 🔴 | `git ls-files` | Short README per folder; machine-checked folders (corpus collections, sample patient, tutorial corpus) get theirs one level up |
| R3 | History retrievals are audited with the tool-call id as `run_id`, in a separate format | 🔴 | `knowledge_tools.py` (`run_id=ctx.call_id`); trace shows `"run_id": "tc-12"` | Real run id; write through the run's `AuditLog` |
| R4 | No committed P2 evaluation, although architecture-v2 §5 ties v0.2 to it. Identical detection was verified locally (dev 1.0/1.0/1.0; stress R 0.55, 5 root causes, both modes) | 🔴 | `eval/reports/` has only `prototype1.*` | Commit the condition-A P1-vs-P2 comparison now, or run the full evaluation plan first |
| R5 | Sandbox image 250 → 706 MB: the Dockerfile installs the knowledge-base dependencies | 🟠 | `Dockerfile`; `docker image ls` | `requirements-sandbox.txt` |
| R6 | `backfill --reject X` adds to the default instead of replacing it | 🟠 | argparse `append` + list default | Fix the default handling |
| R7 | A cited explanation can state this week's numbers as if from the guideline (`kb_numbers` accepts source or facts) | 🟠 | `report/knowledge.py` `check_cited` | In explanations: source numbers only |
| R8 | The report shows internal paths and commands in `knowledge.reason` | 🟠 | `services.py` → `render.py` | Short clinician text; full reason in the audit |
| R9 | P2 output depends on today's date (expiry filter) | 🟠 | `retrieval/search.py` | Use the report window's end date |
| R10 | `.DS_Store` tracked; it reveals a local `papers` folder name | 🟡 | `git show HEAD:.DS_Store` | Kept by the student's choice |
| R11 | `tutorials/03_m3_tool_use` is only a `.gitkeep` | 🟡 | `git ls-files` | Remove or add a pointer README |
| R12 | Chroma server without authentication (bound to 127.0.0.1) | 🟡 | `docker-compose.yml` | Document |
| R13 | A symlink in a corpus folder could point outside it; prompt attribute values are not escaped | 🟡 | `models.py`; `write_narrative.py` | Resolve paths; escape |
| R14 | Circular package dependency `knowledge` ↔ `agent.memory` | 🟡 | `knowledge/history.py` | Move `memory.py` or document |

## Resolution (2026-12-14, approved by the student)

| # | Resolution | Evidence |
|---|---|---|
| R1 | ✅ README diagram redrawn (P1/P2, knowledge base, history, tracing); status, layer table, roadmap and limitations updated. `knowledge-base.md` §9 redrawn as implemented, with an unbuilt list. `architecture-v2.md` §2 has a built/partial/planned status table. ADR 0014 marked implemented | `README.md`, `docs/architecture/*` |
| R2 | ✅ 46 folder READMEs. Machine-checked folders (corpus collections, sample patient, tutorial corpus) are documented by their parent README | `git ls-files` folder check |
| R3 | ✅ The registry writes one `retrieval` audit event per knowledge call (who: run id, agent version, node, requested_by, on_behalf_of; what: tool, query, k, rule; which collection; result ids and scores, or the refusal); history scope carries the real run id; the separate `history_retrieval` lines are gone from runs | `tests/agent/test_run_tracing.py` |
| R4 | ✅ [p2_detection_check.md](../../eval/reports/p2_detection_check.md): P1 = P2 detection on dev and stress, P2 overhead, honest notes. The full P2 evaluation is still to come | `eval/reports/` |
| R5 | ✅ `requirements-sandbox.txt` for the image | `Dockerfile` |
| R6 | ✅ `--reject` replaces the default; `--no-default-reject` | `test_r6_reject_flag_replaces_the_default` |
| R7 | ✅ Numbers in explanation sentences must come from the cited sources | `test_r7_…` |
| R8 | ✅ Clinician text in the report; the technical reason only in the audit and summary | `test_p2_without_knowledge_base_still_reports` |
| R9 | ✅ Expiry is judged on the report week's end date | `test_r9_…` |
| R10 | Kept (the student's choice) | – |
| R11 | ✅ Folder removed | – |
| R12 | Documented (localhost only) | `docker-compose.yml` comment |
| R13 | ✅ Corpus paths must resolve inside their collection; prompt attributes escaped | `test_r13_…` |
| R14 | Documented here; left as is (lazy import, no cycle at import time) | – |

Also added (approved): per-run OpenTelemetry tracing and the `trace.html` / `trace.md` run viewer (ADR 0014).
