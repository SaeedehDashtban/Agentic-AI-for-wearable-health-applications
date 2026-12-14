# Tutorial M2: Reflection on heart-rate summaries

DeepLearning.AI *Agentic AI*, Module 2 (reflection, why not just direct generation, evaluating reflection, external feedback). The ideas are reimplemented on our own use case; no course lab code is used.

## Concept

**Reflection** = generate → critique → revise. The question is *who* critiques, and *what information* the critic has.

1. **Self-reflection.** The same LLM critiques its own draft, seeing the same input it used to write it. It adds no new information.
2. **Reflection with external feedback.** The critic is **code**. [`check_summary_numbers`](../../src/agent/guardrails/number_check.py) recomputes the facts from the data and checks *every* number in the draft: labelled values, max-HR day, each flag's time, duration and peak, coverage percentages, and any stray number. This mirrors checking generated SQL by looking at the real query results. Each problem comes back with a fix hint (`[fix: 118 -> 152]`), and the LLM revises. The loop repeats until the checker passes, up to 2 rounds.

```mermaid
flowchart LR
    G["Generate draft<br/>(direct or workflow)"] --> D["Draft"]
    D --> SC["Self-critique<br/>(same LLM, same input)"]
    SC -- "issues" --> R1["Revise (LLM)"]
    SC -- "ISSUES: none" --> O1["Output"]
    R1 --> O1
    D --> NC["Number checker<br/>(code + true facts)"]
    NC -- "issues + fix hints" --> R2["Revise (LLM)"]
    R2 --> NC
    NC -- "all numbers match<br/>or 2 rounds" --> O2["Output"]
```

Both critics are applied to both M1 drafts: (a) direct generation and (b) the decomposed workflow.

## How to run

From the repo root, with the venv active:

```bash
python tutorials/02_m2_reflection/run_m2.py                  # offline, simulated LLM (default)
pytest tutorials/02_m2_reflection                            # tests, offline
python tutorials/02_m2_reflection/run_m2.py --llm gemini     # real Gemini API (free tier)

# Clean comparison: one pinned model for every call (no switching models mid-run)
python tutorials/02_m2_reflection/run_m2.py --llm gemini --no-fallback
python tutorials/02_m2_reflection/run_m2.py --llm gemini --no-fallback --model gemini-3.5-flash-lite
```

The report includes a **Models used** column and, per case, which model answered. Pinned runs are saved separately as `eval/reports/m2_gemini_<model>_pinned.md`, so they don't overwrite earlier runs. With `--no-fallback`, a case whose model stays overloaded is recorded as an API error rather than being answered by a different model.

**LLM:** we use **Google Gemini** through the official `google-genai` SDK. The model is set in one place, [src/agent/config.py](../../src/agent/config.py) (`gemini-3.6-flash`, a free-tier Flash model; falls back to `gemini-3.5-flash-lite` if overloaded). All calls go through the wrapper in [src/agent/llm.py](../../src/agent/llm.py), which:
- retries transient errors (429, 503, 504) with exponential backoff and falls back to the next model;
- spaces tutorial calls at least 6 s apart.

A Gemini run makes about 50 calls, so expect about 5–6 minutes. Tests stay fully offline.

Each run writes its table to `eval/reports/m2_<backend>.md`. The eval is the same as in M1: 5 cases, 26 key facts, plus the unsupported-number lines metric.

## Results

### Real model: Gemini (run 2026-11-23, preliminary)

> ⚠️ **Preliminary, single run.** Google's API was heavily overloaded during this run (constant 503/429), which caused two problems:
> - **The model changed mid-run.** The wrapper fell back from `gemini-3.6-flash` to the smaller `gemini-3.5-flash-lite` partway through, so different setups were partly answered by different models. Some differences may come from the model, not the reflection method.
> - **5 cases were lost to API errors** and are excluded from the scores (see the last column).
>
> A clean comparison needs one pinned model and repeated runs.

| Condition | Key facts correct | Cases fully correct | Unsupported-number lines | LLM calls | API errors |
|---|---|---|---|---|---|
| (a) direct | 26/26 (100%) | 5/5 | 2 | 5 | 0 |
| (a) direct + self-reflection | 19/20 (95%) | 3/4 | **7** | 13 | 1 |
| (a) direct + external feedback | 15/15 (100%) | 3/3 | **0** | 6 | 2 |
| (b) workflow | 25/26 (96%) | 4/5 | 0 | 5 | 0 |
| (b) workflow + self-reflection | 26/26 (100%) | 5/5 | 0 | 10 | 0 |
| (b) workflow + external feedback | 26/26 (100%) | 5/5 | 0 | **5** | 0 |

The report is saved in `eval/reports/m2_gemini.md`. What the run suggests (to be confirmed):
- **Self-reflection made direct drafts worse.** Unsupported-number lines went from 2 to 7, and on the normal week the revised summary **invented a LOW_HR_EPISODE** that is not in the data. Without ground truth, the critic flagged "issues" and the reviser introduced new errors. That's the opposite of the simulator's "no change".
- **External feedback brought unsupported numbers to 0** on the cases that completed. That matches the simulator's mechanism.
- **The plain workflow once dropped the required disclaimer line** (25/26). A cheap deterministic format check would catch this; the number checker doesn't look for it.
- **Workflow + external feedback cost no extra calls** (5 calls, 5 cases): every workflow draft already passed the number checker.

### Simulated LLM (offline, for tests and the mechanism)

> ⚠️ The simulator ([sandbox/simulated_llm.py](../../sandbox/simulated_llm.py)) reads only the first 2 days of raw CSV by design, and its self-critic shares that blind spot. These numbers show *mechanisms*, not real-model performance.

Backend: `mock` (simulated LLM)

| Condition | Key facts correct | Cases fully correct | Unsupported-number lines | LLM calls |
|---|---|---|---|---|
| (a) direct | 20/26 (77%) | 2/5 | 11 | 5 |
| (a) direct + self-reflection | 20/26 (77%) | 2/5 | 11 | 10 |
| (a) direct + external feedback | 22/26 (85%) | 2/5 | **0** | 10 |
| (b) workflow | 26/26 (100%) | 5/5 | 0 | 5 |
| (b) workflow + self-reflection | 26/26 (100%) | 5/5 | 0 | 10 |
| (b) workflow + external feedback | 26/26 (100%) | 5/5 | 0 | **5** |

How to read the table:
- **Self-reflection changed nothing and doubled the cost.** The critic had no information the generator lacked, so it found "no issues". This is the case where self-reflection can't help.
- **External feedback removed every wrong number** (11 → 0 lines) and fixed the 2 wrong max-HR values. It **did not** recover the 4 missed flags: the checker only verifies what *is* written and can't see what's *missing*.
- **External feedback on the workflow cost 0 extra LLM calls.** The checker passed on the first try, so no revision was needed. Code-based critics are cheap when the draft is already right.

## What I learned

*(First-draft takeaways from building this; edit them into your own words.)*

- **Reflection is only as good as the critic's information.** A self-critic with the same blind spot as the generator adds cost, not accuracy. External feedback works because it brings in *new* ground truth.
- **Self-reflection can actively hurt.** In the Gemini run, it increased unsupported numbers and invented a flag. For a clinical summary, an ungrounded "improve this" step is a risk, not a safety net (preliminary, single run, mixed models).
- **A checker catches errors of commission, not omission.** It fixes wrong numbers but cannot add an episode the draft never mentioned. Catching omissions needs a different check, for example "every computed flag appears in the summary".
- **Reflection doesn't replace good decomposition.** Direct + external feedback (85%) still lost to the plain workflow (100%) at twice the calls. Reflection worked best as a cheap safety net *on top of* the workflow.
- **Evaluating reflection means measuring cost too.** The LLM-calls column matters as much as accuracy when deciding whether a reflection step earns its place.
- **Fix hints make feedback actionable.** Structured feedback (`[fix: old -> new]`) is easy for a reviser to apply and easy to test.

## How this maps to our project

- **R1** (no unsupported numbers): `check_summary_numbers` becomes a guardrail on every summary the agent produces. "Unsupported-number lines = 0" is a release criterion.
- **R5** (hard rules bypass the LLM): the checker is deterministic code, so its verdict doesn't depend on LLM self-assessment, which the ACM paper warns is poorly calibrated.
- **R6** (audit trail): each check round and revision is logged in `RunResult.trace`.
- **R8** (evaluation): the same eval now measures accuracy *and* cost per condition.
- **Next:** add an omission check (every computed flag must appear in the summary). In M3 the workflow becomes tool calls the LLM can request.
