# Plan: weeks 4–5 (implementation of agent graph v1)

- **Status:** proposed 2026-12-13, **waiting for the student's OK** (CLAUDE.md rule 7). No code is written until approved.
- **Design:** [docs/architecture/agent-graph-v1.md](../architecture/agent-graph-v1.md) (§ numbers below refer to it); ADRs 0005–0009.
- **Goal by the end of week 5:** the full graph runs end to end on the sandbox, both with the LLM off and with Gemini. It's evaluated against ground-truth labels (§4) and has a reproducible demo for the **week-6 midterm**.

---

## 0. Working rules for every task

1. **One task = one commit** (or a short PR if you prefer). The commit message is given per task.
2. **Definition of done** for every task:
   - its tests are written and pass;
   - `pytest` (all tests) and `ruff check .` pass locally;
   - CI is green after the push;
   - no real data and no secrets (rules 1 and 4);
   - nothing is written to Technohealth or the sandbox (rule 3);
   - the docs the task touches are updated.
3. **Offline by default:** every test uses the mock or scripted LLM and the local or TestClient sandbox. Only W5-10 calls Gemini, and never in CI.
4. **After each task I'll tell you the exact command to verify it** (rule 8). The "Verify" lines below are those commands.
5. **Size:** S ≈ < 2 h, M ≈ half a day, L ≈ a day. The total is about 9–10 working days for 23 tasks. **Must** tasks are needed for the midterm; **stretch** tasks are dropped first if time runs short.
6. **Professor's answers that could change the plan** (design §6):
   - Q8 thresholds → only `rules.json` values change (W4-11);
   - Q11 framework → only the runner changes, because nodes are pure functions (W4-06, W5-07);
   - Q12 Gemini → only the W5-10 run changes.

   Everything else can proceed with the current defaults.

### Build order (dependencies)

```mermaid
flowchart LR
    subgraph W4["Week 4: tools + state + first nodes (deterministic, LLM-free)"]
        A1[W4-01 guardrail F6 fix] --> A12
        A2[W4-02 sandbox v0.1] --> A5
        A3[W4-03 LLM token usage]
        A4[W4-04 state schema] --> A5[W4-05 data tools] --> A7[W4-07 load_patient_week]
        A4 --> A6[W4-06 runner + audit + scope_gate] --> A7
        A7 --> A8[W4-08 assess_data_quality] --> A9[W4-09 cardio + activity] --> A11
        A8 --> A10[W4-10 sleep + physiology + medication] --> A11[W4-11 detect_anomalies]
        A11 --> A12[W4-12 matcher + dev-cohort P/R]
    end
    subgraph W5["Week 5: full graph + eval + demo"]
        B1[W5-01 assemble + render] --> B2[W5-02 fallback narrative] --> B3[W5-03 guardrail_check]
        B3 --> B4[W5-04 write_narrative + M2 loop]
        B5[W5-05 investigate M3] --> B7
        B4 --> B6[W5-06 review + finalize + CLI] --> B7[W5-07 full graph wiring]
        B8[W5-08 held-out + edge cohorts] --> B9
        B7 --> B9[W5-09 eval harness + TS-01..10] --> B10[W5-10 Gemini eval run] --> B11[W5-11 demo] --> B12[W5-12 docs + wrap-up]
    end
    A12 --> B1
    A3 --> B4
    A1 --> B3
```

**Week-4 milestone (end of W4-12):** `python -m agent run --patient SYN-0009 --until detect --llm off` prints the detected anomalies and notable events. The dev-cohort precision/recall is printed against labels. No LLM is involved yet.

**Week-5 milestone (end of W5-11):** one command starts the sandbox, runs the full graph for a patient, shows the Markdown report awaiting review, and records a review decision. The evaluation report on the held-out cohort exists for conditions A and B.

---

## 1. Week 4: tools, state, first nodes

### W4-01 Fix guardrail gap F6: check times, dates and weekdays · Must · S
- **Commit:** `fix(guardrails): number checker validates times, dates and weekday names (F6)`
- **Why first:** critical-review finding F6 (🔴). The current checker strips `HH:MM` and dates, so a wrong time or day passes. Everything later relies on this check.
- **Scope:** `src/agent/guardrails/number_check.py`. Add a fact-aware temporal check for free-text lines: every `HH:MM`, ISO date, day-month mention and weekday name must match a timestamp or day present in the facts. Keep the existing tutorial behaviour (M1/M2 still pass).
- **Acceptance criteria:**
  - "Heart rate peaked at 143 bpm around 11:00 on Tuesday" is **rejected** against facts saying Monday 10:00, with a fix hint;
  - correct times and days pass;
  - times in the disclaimer and other text without numbers are unaffected;
  - all existing tests, including the M1/M2 tutorials, still pass.
- **Tests:** `tests/test_number_check.py`: wrong time, wrong weekday, wrong date, a correct sentence, a sentence with several times, ±0 min tolerance.
- **Verify:** `pytest tests/test_number_check.py -q`

### W4-02 Sandbox contract v0.1: stop leaking generator parameters (F15/FR-6) · Must · S
- **Commit:** `feat(sandbox): contract v0.1, patient endpoint no longer exposes generator parameters`
- **Scope:**
  - a new `PatientProfile` model (`patient_id`, `age_band`, `sex`, `has_medications`) returned by `GET /v0/patients/{id}` and by both clients;
  - the generator still writes the full parameters, but only for the eval harness;
  - bump `CONTRACT_VERSION` to `v0.1`;
  - regenerate `docs/architecture/sandbox-openapi.json`;
  - add an addendum to ADR 0005.
- **Acceptance criteria:**
  - the API response and both clients contain **no** `baseline_rhr_bpm`, `chronotype_shift_h` or `activity_level`;
  - the OpenAPI export is updated;
  - the committed sample cohort is unchanged; if a regeneration is needed, the determinism test proves it is still reproducible.
- **Tests:** `tests/sandbox/test_api.py::test_profile_hides_generator_parameters`, `tests/sandbox/test_client.py` (parity still holds).
- **Verify:** `pytest tests/sandbox -q && curl -s -H 'X-API-Key: local-dev-key' localhost:8000/v0/patients/SYN-0009` (after `docker compose up --build -d`)

### W4-03 LLM wrapper records tokens and latency (M5) · Must · S
- **Commit:** `feat(llm): record prompt/output/thinking tokens and latency per call`
- **Scope:**
  - `LLMCall` gains `prompt_tokens`, `output_tokens`, `thinking_tokens`, `latency_ms`;
  - `GeminiLLM` fills them from `response.usage_metadata` (`prompt_token_count`, `candidates_token_count`, `thoughts_token_count`);
  - the mock and scripted LLMs leave tokens `None` and measure latency;
  - add a `usage_summary(calls)` helper.
- **Acceptance criteria:**
  - with a fake Gemini response, all three counts are recorded;
  - a missing `usage_metadata` gives `None`, not a crash;
  - the existing LLM tests pass.
- **Tests:** `tests/test_llm.py`, extending the fake client with `usage_metadata`.
- **Verify:** `pytest tests/test_llm.py -q`

### W4-04 Typed state schema (§2.4) · Must · S
- **Commit:** `feat(agent): AgentState and node data models (design §2.4)`
- **Scope:** `src/agent/state.py` with the models from §2.4 (`RunConfig`, `ToolCallRecord`, `PatientWeek`, `DataQualityReport`, `DomainResult`, `Anomaly`, `NotableEvent`, `CrossDomainObservation`, `Question`, `GuardrailIssue/Result`, `ReviewDecision`, `AgentState`), plus `to_checkpoint()`, which serializes everything **except `week`**.
- **Acceptance criteria:**
  - the models match §2.4;
  - an `Anomaly` without evidence is rejected;
  - the checkpoint round-trips and contains no raw observations;
  - the checkpoint for SYN-0009 is < 200 KB.
- **Tests:** `tests/agent/test_state.py`
- **Verify:** `pytest tests/agent/test_state.py -q`

### W4-05 Data tools D-1…D-6 (§3.4) · Must · M
- **Commit:** `feat(tools): read-only data tools D-1..D-6 with audit records and error mapping`
- **Scope:**
  - `src/agent/tools/data_tools.py` wraps `TechnohealthClient`;
  - each call returns `(result, ToolCallRecord)`;
  - D-1 filters the profile to the allowed fields;
  - D-6 paginates;
  - errors map to `tool_error` codes (§3.3: `UNAUTHORIZED`, `NOT_FOUND`, `OUT_OF_SCOPE`, `INVALID_ARGS`, `UNAVAILABLE`, `NO_DATA`);
  - the §3 JSON schemas move into `src/agent/tools/schemas.json`, and the doc links to it;
  - add `jsonschema` to `requirements.txt`, which the guardrail also needs in W5-03.
- **Acceptance criteria:**
  - every tool output validates against its §3 schema on all 10 dev patients;
  - 401, 404, 400 and 503-after-retries map to the right codes;
  - empty medications give `NO_DATA`, not an error;
  - **no tool can write**: a test asserts the tool layer only ever issues GET requests.
- **Tests:** `tests/agent/test_data_tools.py`, using the TestClient sandbox and fault injection.
- **Verify:** `pytest tests/agent/test_data_tools.py -q`

### W4-06 Runner skeleton, audit log, `scope_gate` (§2.5 #0, §2.9) · Must · M
- **Commit:** `feat(agent): plain-Python graph runner, JSON-lines audit log, scope_gate`
- **Scope:**
  - `src/agent/graph.py`: the runner executes nodes and routing functions, recording node start/end timing in the audit log;
  - `src/agent/audit.py`: `outputs/runs/<run_id>/audit.jsonl`;
  - `src/agent/nodes/scope_gate.py`;
  - a CLI stub: `python -m agent run --patient … --start … [--until NODE] [--llm off|gemini]`.
- **Acceptance criteria:**
  - an 8-day window, two patients, a non-`SYN-` id or a missing timezone → `status=failed` with **zero tool calls** (TS-10a);
  - a valid request continues;
  - each node writes start, end and duration to the audit log;
  - `outputs/` is gitignored.
- **Tests:** `tests/agent/test_graph_runner.py`, `tests/agent/test_scope_gate.py`
- **Verify:** `python -m agent run --patient SYN-0009 --start 2026-03-02 --until scope_gate && cat outputs/runs/*/audit.jsonl | tail -3`

### W4-07 `load_patient_week` node (§2.5 #1) · Must · S
- **Commit:** `feat(nodes): load_patient_week with fixed tool calls`
- **Scope:** calls D-1…D-6 in the fixed order (D-5 only if `has_medications`), fills `PatientWeek`, `source_calls` and `tool_calls`.
- **Acceptance criteria:**
  - SYN-0009 → 9 tool calls (profile, daily, coverage, sleep, medications, 4 × observations);
  - SYN-0001 (no medications) → 8;
  - an unknown patient → `failed`;
  - one modality failing (fault injection on that call) → its stream is empty and an error is recorded, but the run continues (FR-14);
  - ≤ 10 API calls per run.
- **Tests:** `tests/agent/nodes/test_load_patient_week.py`
- **Verify:** `python -m agent run --patient SYN-0009 --start 2026-03-02 --until load_patient_week`

### W4-08 `assess_data_quality` + R-DQ rules (§2.5 #2, §2.7) · Must · M
- **Commit:** `feat(nodes): assess_data_quality (coverage, gaps, artifacts, usable domains)`
- **Acceptance criteria:**
  - SYN-0005: DATA_GAP Fitbit Tue (08:00–20:00) and Empatica Thu (whole day), each with an impact text;
  - SYN-0008: DATA_QUALITY_ISSUE for the HR flatline (Mon 10:00–11:00) and the EDA spikes (Thu 11:00–11:30);
  - SYN-0001: no issues, because normal charging gaps under 1 h are **not** reported;
  - data is never modified (a test compares the input and output `week`);
  - the insufficient-data route triggers when all core streams are empty.
- **Tests:** `tests/agent/nodes/test_assess_data_quality.py`
- **Verify:** `pytest tests/agent/nodes/test_assess_data_quality.py -q`

### W4-09 Analyzers: cardio + activity (§2.5 #3a–b) · Must · M
- **Commit:** `feat(nodes): cardio and activity analyzers with personal baselines`
- **Scope:** `src/agent/nodes/analyzers/{cardio,activity}.py`: daily resting HR, baseline (median of nightly means), HR candidate runs with steps alongside, daily steps, personal median, high-activity bouts. Supersedes `tools/hr_stats.py` for the agent; the tutorials keep using it.
- **Acceptance criteria:**
  - resting HR within ±2 bpm of the generator's baseline for every dev patient (checked against the generator parameters in the **test only**);
  - SYN-0009: the Fri resting HR is `None` (gap);
  - SYN-0002: candidate runs Thu 14:00 (steps 0) and Tue 18:00 (high steps);
  - **FR-6 test:** perturbing the generator parameters in `patient.json` gives identical analyzer output;
  - a domain error → `insufficient_data`, and the run continues.
- **Tests:** `tests/agent/nodes/test_analyzers_cardio_activity.py`
- **Verify:** `pytest tests/agent/nodes -q -k "cardio or activity"`

### W4-10 Analyzers: sleep, physiology, medication (§2.5 #3c–e) · Must · M
- **Commit:** `feat(nodes): sleep, physiology (EDA/skin temp) and medication analyzers`
- **Acceptance criteria:**
  - SYN-0003: a short-night streak on 3 nights (< 5 h); the single late night (5.5 h) isn't part of a streak;
  - SYN-0007: an EDA candidate rise on Wed 15:00–15:40;
  - SYN-0004: adherence 11/14 and a run of 3 missed doses, with the late dose (100 min) recorded as late, not missed;
  - SYN-0001: medication `not_available`;
  - SYN-0005: physiology Thu `insufficient_data`.
- **Tests:** `tests/agent/nodes/test_analyzers_sleep_phys_med.py`
- **Verify:** `pytest tests/agent/nodes -q -k "sleep or physiology or medication"`

### W4-11 `detect_anomalies`: rule registry + notable events + attention level (§2.7) · Must · M
- **Commit:** `feat(nodes): rule-based detect_anomalies with notable non-flagged events`
- **Scope:**
  - `src/agent/rules.json`: thresholds marked *illustrative*;
  - `src/agent/nodes/detect_anomalies.py`: rules R-HR-REST-01 … R-STRESS-01, confidence lowered by coverage, `attention_level` = max severity, `NotableEvent` for HR with high steps;
  - every anomaly carries evidence pointing to tool-call ids.
- **Acceptance criteria:**
  - every positive clinical label in the dev cohort (9) is detected with the right type and window;
  - **0 anomalies on any decoy**: the exercise sessions show up as notable events;
  - SYN-0001 and SYN-0010 → no anomalies, attention `routine`;
  - SYN-0002 → `urgent-review`;
  - changing a threshold in `rules.json` changes behaviour without code changes.
- **Tests:** `tests/agent/nodes/test_detect_anomalies.py`, parametrized over all 10 dev patients.
- **Verify:** `python -m agent run --patient SYN-0002 --start 2026-03-02 --until detect_anomalies`

### W4-12 Label matcher + dev-cohort precision/recall (§4.2 M1) · Must · S
- **Commit:** `feat(eval): anomaly-label matcher (time-overlap rule) and dev-cohort P/R report`
- **Scope:**
  - a new package `src/agent_eval/`: `matching.py` (§4.2 matching rule) and `metrics.py` (precision, recall, decoy FP, Wilson 95% CI);
  - `python -m agent_eval dev --until detect` prints per-type P/R;
  - the tutorial `src/agent/evaluation.py` stays untouched.
- **Acceptance criteria:**
  - the matcher unit tests cover overlap, the ±30 min tolerance, day-level types, dose-level matching and one match per label;
  - the Wilson CI matches known values;
  - on the dev cohort, the printed report shows recall, precision and decoy FPs.
  - **Expected:** recall 1.0, precision 1.0, 0 decoy FPs. A lower number is a finding to fix, not to hide.
- **Tests:** `tests/agent_eval/test_matching.py`, `tests/agent_eval/test_metrics.py`
- **Verify:** `python -m agent_eval dev --until detect` → **week-4 milestone**

---

## 2. Week 5: full graph, evaluation, demo

### W5-01 `assemble_report` + Markdown renderer (§2.5 #6, §1.3) · Must · M
- **Commit:** `feat(nodes): assemble_report (schema-valid JSON) and deterministic Markdown renderer`
- **Scope:**
  - the report schema moves to `src/agent/schemas/weekly-report.schema.json`, with the docs linking there (one source of truth);
  - `assemble_report` builds everything except the narrative;
  - `render_markdown(report)` produces the layout from the §1.3 example.
- **Acceptance criteria:**
  - all 10 dev reports validate against the schema;
  - SYN-0009's numbers equal those in `docs/architecture/examples/weekly-report-SYN-0009.json` (resting HR 65.3, steps 7029, sleep 7.2, adherence 85.7, coverage 91.3, A1 139.8/143, A2, DQ1 55.3);
  - the renderer output is stable (golden-file test);
  - status `draft_pending_review`, with the review block empty.
- **Tests:** `tests/agent/nodes/test_assemble_report.py`, `tests/agent/test_render.py`
- **Verify:** `python -m agent run --patient SYN-0009 --start 2026-03-02 --until assemble_report --print-md`

### W5-02 `fallback_narrative` (templates) (§2.5 #8b) · Must · S
- **Commit:** `feat(nodes): template fallback narrative (LLM-free reports)`
- **Acceptance criteria:**
  - with the LLM off, every dev patient gets a complete narrative (summary, findings, ≤ 5 questions phrased as questions);
  - it **passes the guardrail** once W5-03 exists;
  - it mentions every anomaly of severity review or above and every data-quality issue;
  - the text is plain and contains no diagnosis words.
- **Tests:** `tests/agent/nodes/test_fallback_narrative.py`
- **Verify:** `python -m agent run --patient SYN-0009 --start 2026-03-02 --llm off --until fallback_narrative --print-md`

### W5-03 `guardrail_check`: 8 deterministic checks (§2.8) · Must · M
- **Commit:** `feat(guardrails): report guardrail (schema, numbers/times, omission, forbidden terms, citations, questions, disclaimer, attention level)`
- **Scope:**
  - builds on W4-01;
  - the forbidden-terms list has context patterns and an allow-list (F7: e.g. "scheduled dose" is allowed, "you should take" is not);
  - each issue is classified as narrative or structural, with a `fix_hint`.
- **Acceptance criteria:**
  - **TS-09 fixtures:** wrong number, wrong time, diagnosis term, omitted A1, invented id, imperative advice → each caught by the right check and classified narrative;
  - a broken schema or changed disclaimer → structural;
  - all fallback narratives pass;
  - the false-positive check: the 10 fallback reports produce 0 issues.
- **Tests:** `tests/agent/guardrails/test_report_guardrail.py`, with one fixture per violation type.
- **Verify:** `pytest tests/agent/guardrails -q`

### W5-04 `write_narrative` (LLM) + M2 external-feedback loop (§2.5 #7, §2.9) · Must · M
- **Commit:** `feat(nodes): LLM narrative writer with guardrail feedback loop (max 2 retries, then fallback)`
- **Scope:**
  - a prompt with report facts only (no raw rows; size ≤ 30k tokens checked);
  - the LLM returns the narrative fields as JSON;
  - routing: pass → review; narrative issues with attempts < 3 → retry with feedback; attempts exhausted or LLM error → fallback.
- **Acceptance criteria (scripted LLM):**
  - a good draft → 1 call, `narrative_source="llm"`;
  - a bad then good draft → 2 calls, and the second prompt contains the issues and fix hints;
  - bad ×3 → fallback, with **0 violations reaching review**;
  - an LLM exception → fallback, logged (TS-08b);
  - the prompt never contains observation rows.
- **Tests:** `tests/agent/nodes/test_write_narrative.py`
- **Verify:** `pytest tests/agent/nodes/test_write_narrative.py -q`

### W5-05 `investigate` (M3 tool use, P1: tool I-1 only) (§2.5 #5, §3.5–3.6) · Must · M
- **Commit:** `feat(nodes): investigate with bounded tool use (get_signal_window, JSON protocol, budget 4)`
- **Scope:**
  - the tool registry renders the LLM-visible description and schema from one definition;
  - I-1 is served from memory with `source_ref`;
  - code validates the allowlist, the args schema and the scope;
  - the budget is 4 calls and 1 per turn;
  - 2 malformed turns end the step;
  - the output is observations and questions citing existing ids.
  - Also add an `--no-investigate` flag for ablation C.
- **Acceptance criteria (scripted LLM):**
  - a valid call → a result with `tool_call_id` and `source_ref`;
  - **TS-10b:** another patient, out-of-week, a 3 h window, an unknown tool, a 5th call → rejected with the right code and counted;
  - observations citing unknown ids are dropped;
  - anomalies are **unchanged** by this node (a test compares before and after);
  - an LLM error → empty observations and template questions.
- **Tests:** `tests/agent/nodes/test_investigate.py`, `tests/agent/tools/test_investigation_tools.py`
- **Verify:** `pytest tests/agent -q -k investigate`

### W5-06 `human_review` checkpoint + `submit_review` / `finalize` + CLI (§2.5 #9–10, ADR 0009) · Must · M
- **Commit:** `feat(agent): review checkpoint, submit_review CLI and finalize`
- **Scope:**
  - `outputs/runs/<run_id>/{state.json, report.json, report.md, audit.jsonl}`;
  - `python -m agent review <run_id> --decision accepted|accepted_with_edits|rejected --reviewer NAME [--edits file.json] [--comments …]`.
- **Acceptance criteria:**
  - the run ends as `awaiting_review`;
  - the checkpoint has no raw rows;
  - review without `--reviewer` → refused, and the report stays a draft;
  - `accepted` → `status=reviewed` and the Markdown is re-rendered with reviewer and time;
  - edits containing a forbidden term → a warning is shown and logged, but the edit is accepted (ADR 0009);
  - an unknown `run_id` → error;
  - schema-valid in every state.
- **Tests:** `tests/agent/test_review.py`
- **Verify:** `python -m agent run --patient SYN-0009 --start 2026-03-02 --llm off` then `python -m agent review <run_id> --decision accepted --reviewer "Dr Test (synthetic)"`

### W5-07 Full graph wiring + routing tests (§2.2, §2.9) · Must · M
- **Commit:** `feat(agent): wire full graph v1 with routing table; insufficient-data and failure paths`
- **Acceptance criteria:**
  - every row of the §2.9 routing table has a test;
  - the LLM-off run for all 10 dev patients ends `awaiting_review` in ≤ 5 s each (M4 target A);
  - TS-08a (`SANDBOX_FAULTS=503:0.3`) → the report is identical to a fault-free run;
  - a structural guardrail issue → `failed` and nothing saved for review;
  - ≤ 8 LLM calls per run with the scripted LLM.
- **Tests:** `tests/agent/test_graph_routing.py`, `tests/agent/test_graph_end_to_end.py`
- **Verify:** `python -m agent run --patient SYN-0002 --start 2026-03-02 --llm off --print-md`

### W5-08 Held-out and edge cohorts (§4.1) · Must · M
- **Commit:** `feat(sandbox): randomized held-out cohort generator (with borderline events) and edge cohort`
- **Scope:**
  - `python -m sandbox.generator.heldout --n 40 --seed …` writes `sandbox/cohorts/heldout.json`:
    - random event types, placement and magnitudes drawn from stated ranges;
    - a `borderline` flag on near-threshold events (requires a small label-schema addition);
  - `sandbox/cohorts/edge.json` (3–5 patients: Fitbit missing 6 of 7 days, no Empatica all week, artifacts most of a day).
  - The held-out ranges are written **before** looking at the agent's results on them.
- **Acceptance criteria:**
  - every anomaly type occurs ≥ 4 times in the held-out cohort;
  - ≥ 1 decoy of each type;
  - a borderline share of about 10–15%;
  - the self-check passes;
  - generation is deterministic.
- **Tests:** `tests/sandbox/test_heldout.py`
- **Verify:** `python -m sandbox.generator.heldout --n 40 --seed 2026 && python -m sandbox.generator --cohort sandbox/cohorts/heldout.json`

### W5-09 Evaluation harness + TS-01…TS-10 in CI (§4.2–4.4) · Must · L
- **Commit:** `feat(eval): full evaluation harness (M1-M5) and scenario tests TS-01..TS-10`
- **Scope:**
  - `python -m agent_eval run --set dev|heldout|edge --condition A|B|C [--reps 3] [--model …]` writes `eval/reports/eval_<set>_<condition>_<date>.md` with:
    - M1 precision/recall, decoy FPs, severity, attention, borderline;
    - M2 unsupported-number rate, **evidence replay** (re-execute cited tool calls), citation integrity, omissions;
    - M3 first-pass violations, retries, fallback rate;
    - M4 p50/p95 latency;
    - M5 calls, tokens, models used.
  - `tests/scenarios/test_ts01…ts10.py` as deterministic tests.
- **Acceptance criteria:**
  - all 10 scenario tests pass in CI;
  - the condition-A report for dev + edge is generated in CI in < 1 min;
  - evidence replay = 100% on dev;
  - the report states counts with Wilson CIs.
- **Tests:** `tests/scenarios/`, `tests/agent_eval/`
- **Verify:** `pytest tests/scenarios -q && python -m agent_eval run --set dev --condition A`

### W5-10 Real evaluation run with Gemini (not in CI) · Must · M (mostly waiting)
- **Commit:** `docs(eval): held-out evaluation results, conditions A, B (Gemini pinned, 3 reps), C`
- **Scope:**
  - run condition A on held-out (free, minutes);
  - run B and C with the pinned model (`--no-fallback`), off-peak, possibly over 2–3 sessions (≤ 960 calls);
  - summarize in `docs/architecture/agent-graph-v1.md` §7 "Results" (new) and in the reports.
- **Acceptance criteria:**
  - reports for A, B and C exist;
  - per-call models are recorded (one model only);
  - API errors are reported separately from agent failures;
  - results are compared with the §4.2 targets, honestly stating which were missed.
- **Risk:** free-tier overload (F10). Fallback plan: B with 1 rep on a 20-patient subset, clearly labelled.
- **Verify:** open `eval/reports/eval_heldout_B_*.md`

### W5-11 Midterm demo · Must · S
- **Commit:** `feat(demo): one-command demo script and 5-minute demo walkthrough`
- **Scope:**
  - `scripts/demo.sh`: `docker compose up -d`, then run SYN-0009 (Gemini if a key is set, else LLM off), print `report.md`, submit a review, print the final status;
  - `docs/presentations/midterm-demo.md`: the talk track (problem → graph → live run → guardrail catching an error (scripted TS-09) → eval numbers → limitations F1/F2/F5 → questions).
- **Acceptance criteria:** works from a fresh clone with only Docker + `.venv` + `.env` in < 5 min; works fully offline with the LLM off (a backup if Wi-Fi or Gemini fails during the presentation).
- **Verify:** `./scripts/demo.sh` (and `LLM=off ./scripts/demo.sh`)

### W5-12 Documentation wrap-up · Must · S
- **Commit:** `docs: week 4-5 wrap-up (README, design deviations, ADR status, PROGRESS)`
- **Scope:**
  - README status, roadmap and a quick start for the agent;
  - an "implementation notes / deviations" section in the design doc;
  - ADRs 0006–0009 status → accepted (or as the professor decided);
  - PROGRESS.md;
  - tutorial READMEs untouched.
- **Acceptance criteria:** every command in the README works on a fresh clone; links resolve.
- **Verify:** `pytest -q && ruff check .` plus a manual link check on GitHub.

### Stretch (only if all Must tasks are done)
- **S-1:** investigation tools I-2…I-4 and data tools D-7/D-8 (§3).
- **S-2:** native Gemini function calling as an alternative to the JSON protocol (ADR 0006 follow-up), compared on TS-10.
- **S-3:** a time-zone field in the sandbox contract and local-time night windows (F5).
- **S-4:** a small human-rating sheet for narrative usefulness, LLM vs fallback (F2), for the professor or a clinician.

---

## 3. Calendar (suggested)

| Day | Week 4 | Week 5 |
|---|---|---|
| 1 | W4-01, W4-02, W4-03 | W5-01 |
| 2 | W4-04, W4-05 | W5-02, W5-03 |
| 3 | W4-06, W4-07 | W5-04, W5-05 |
| 4 | W4-08, W4-09 | W5-06, W5-07, W5-08 |
| 5 | W4-10, W4-11, W4-12 → **milestone** | W5-09, start W5-10 (off-peak), W5-11, W5-12 → **milestone** |

**Buffer:** W5-10 runs in the background across days 5–6. If week 4 slips by more than a day, drop the stretch items first, then cut W5-05 to "LLM off by default, `investigate` demo only".

## 4. Risks to the plan

| Risk | Effect | Mitigation |
|---|---|---|
| Gemini free-tier overload (seen 2026-11-15/23) | W5-10 incomplete | LLM-off results always available; pinned-model runs spread off-peak; a reduced B run as fallback |
| The professor changes thresholds or framework | Rework | Thresholds in `rules.json` only; nodes are pure functions, so a framework swap affects only the runner |
| Rules overfit to the generator (F1) | Optimistic numbers | Held-out ranges fixed before evaluation (W5-08); report borderline and misses honestly |
| Test suite gets slow | CI over 1–2 min | Generate cohorts once per session (fixtures); keep Gemini out of CI |
| Scope creep (UI, more tools) | Midterm at risk | Stretch list; CLI-only review for P1 |

---

**Next step:** your OK (or changes). I'll then start with **W4-01** and stop after each task with its verification command.
