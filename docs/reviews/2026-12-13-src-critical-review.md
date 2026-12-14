# Critical review of `src/` before v0.1-prototype1 (2026-12-13)

**Scope:** `src/agent/` and `src/agent_eval/` (about 5,800 lines) at commit `e3b17ba` plus the uncommitted evaluation harness.

**Method:** there is no stored "critical-review prompt", so this review uses the same lenses as the design review ([agent-graph-v1.md](../architecture/agent-graph-v1.md) §5), applied to code:
- correctness against the design;
- the CLAUDE.md non-negotiables (synthetic data, clinician support only, least privilege, secrets, tests);
- failure modes;
- safety and privacy;
- evaluation validity.

Evidence is a file and line, or a command that was run.

**Severity:**
- 🔴 **must-fix before tagging**: a wrong result for a clinician, or a broken guarantee;
- 🟠 should-fix, or document as a limitation;
- 🟡 low.

## Findings

| # | Finding | Sev. | Evidence | Action |
|---|---|---|---|---|
| C1 | **Sustained heart-rate episodes are missed when the signal is noisy.** Candidate runs need *unbroken* minutes past the threshold, so ordinary minute-to-minute noise splits a real episode. The same `runs()` grouping is used for EDA rises and activity bouts. | 🔴 | `analyze_cardio.py:78-81`, `_timeseries.runs`. Stress patient SYN-0107: 35 min at a mean of 131.2 bpm, 28/35 minutes ≥ 130, longest unbroken run 9 min, so an urgent-review event goes unreported (`eval/reports/prototype1.md`, Example B) | Allow short dips (`max_dip_minutes`, in `agent.toml`) inside a run, and compute run statistics over *all* samples in the window. Re-run the evaluation: dev must stay perfect with 0 decoy false positives |
| C2 | **The review step trusts `report.json` on disk.** `finalize` stamps whatever `report.json` contains as "Reviewed by …" without checking that it is the report the agent produced and the guardrail passed (kept in `trace/state.json`). A hand-edited file gets a clinician's signature without any check or log entry. | 🔴 | `review.py` `finalize` reads `report_path` | Compare `report.json` with the checkpointed report and refuse on mismatch. Edits must go through `--edits`, which are checked and audited |
| C3 | **A bug in a node crashes the CLI with a traceback.** No `run_summary.json`, no state checkpoint, and the audit log stops mid-run. This breaks "graceful failure" and "full trace". The analyzers are guarded; the other nodes are not. | 🔴 | `run.py` calls `run_week` unguarded | Catch it in `agent.run`: status `crashed`, save the trace and summary with the error, exit 3, print the traceback with `--verbose` |
| C4 | Gemini retry and fallback notices go to **stdout**, mixing with the JSON summary that `agent.run` prints, which breaks `… \| jq`. | 🟠 | `llm.py` `GeminiLLM.log = print` | Send them to stderr |
| C5 | `agent.review --decision accepted --edits f.json` applies the edits but records "accepted", so the audit trail hides that the text was changed. | 🟠 | `review.py` | Edits require `accepted_with_edits` |
| C6 | **The number check has no context.** A wrong number that happens to equal another fact in the report passes (e.g. "max 65 bpm" when 65 is the resting HR). Numbers written as words aren't checked. | 🟠 | `checks.py` `Facts.matches` | Limitation for v0.1. A later fix ties each number to the item that its sentence cites |
| C7 | **The omission check works on words only.** It confirms the summary names the anomaly type and weekday, not that the sentence about it is right. Correctness then relies on the number and time checks. | 🟠 | `checks.py` (end of `run_checks`) | Limitation |
| C8 | The **circuit breaker** trips on the first LLM failure of any kind, after the wrapper's retries. One blocked response sends the rest of the run to the template. | 🟡 | `graph.py` `RunContext.ask` | Intended (conservative); documented in ADR 0011 |
| C9 | **Unchanged design limitations:** UTC treated as local time (F5); baselines from the same week (F4); forbidden terms are a regex list (F7); the guardrail is context-free (C6). | 🟠 | design §5 | README limitations |
| C10 | `run_id` has one-second resolution. Two runs of the same patient-week within a second share a folder. | 🟡 | `run.py` | Later |
| C11 | **Two guardrails in `src/agent`.** The tutorial-era `guardrails/number_check.py`, `tools/hr_stats.py`, `evaluation.py` and `prompts/hr_summary.py` are used only by `tutorials/` and their tests. The agent uses `report/checks.py`. This confuses readers. | 🟡 | grep of imports | State it in the README; move them to `tutorials/` later |

## Checked and found sound

- **Least privilege (rule 3):**
  - the HTTP client only issues GET (`technohealth.py:114-118`);
  - the registry refuses tools that aren't read-only and has per-node allowlists (`registry.py`);
  - the LLM never chooses the patient or the week;
  - its single tool reads from the week already loaded in memory, is limited to 2-hour windows inside the week, and has a call budget.
- **Secrets (rule 4):**
  - no key is tracked in git (`git ls-files | xargs grep AIza` finds nothing);
  - `.env.example` contains placeholders only;
  - the sandbox key is a dummy value.
- **Privacy:**
  - the audit log holds arguments and sizes only, never returned data;
  - `trace/state.json` leaves out the raw week;
  - LLM prompts contain only facts generated by our code: no free text from data sources (e.g. medication names) reaches a prompt, so there is almost no surface for prompt injection.
- **Clinician support (rule 2):**
  - the disclaimer is checked structurally;
  - every report stops at `awaiting_review`;
  - only a named reviewer can finalize it.
- **Tests (rule 5):** the suite runs offline, and LLM calls are mocked or scripted.

## Verdict

The architecture and the safety boundaries hold. Three items (C1–C3) make v0.1's claims or guarantees wrong in specific cases, so they're fixed before tagging. C4 and C5 are fixed too because they cost almost nothing. C6–C11 are documented as limitations.

## Resolution (same day, before tagging v0.1-prototype1)

| # | Status | What changed | Test |
|---|---|---|---|
| C1 | ✅ fixed (mechanism) | `runs(..., max_gap_minutes)` in `_timeseries.py`. Heart-rate runs bridge dips of at most `[rules.cardio] max_dip_minutes = 2`, a value chosen before re-running the failing case. Run statistics now cover all samples in the window, and the evidence says "38 of 40 minutes at or above 130 bpm; dips of at most 2 minutes are bridged". **SYN-0107 is still missed:** its episode also has a **3-minute** dip, so the bridged run is 25 of the 30 minutes required. The tolerance is not raised just to fit this case (circularity). It is a question for the professor. Development and decoy results are unchanged. | `tests/agent/test_review_fixes.py` (C1 tests), `tests/agent_eval/test_harness.py` |
| C2 | ✅ fixed | `finalize` refuses when `report.json` differs from the checkpointed, guardrail-checked report | `test_review_refuses_a_hand_edited_report` |
| C3 | ✅ fixed | `run_week` catches a crashing node: status `failed`, error `<node>: crashed (...)`, audit event `node_crashed` with the traceback, last good state kept. `agent.run` exits 3 | `test_crashing_node_fails_cleanly_with_trace`, `test_run_cli_exit_3_on_crash` |
| C4 | ✅ fixed | Gemini notices go to stderr | `test_gemini_notices_go_to_stderr` |
| C5 | ✅ fixed | `--edits` requires `--decision accepted_with_edits` | `test_edits_require_accepted_with_edits` |
| C6–C11 | documented | README "Limitations" and release notes | – |
