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
python tutorials/02_m2_reflection/run_m2.py --llm anthropic  # optional, real model (costs money)
```

Each run writes its table to `eval/reports/m2_<backend>.md`. The eval is the same as in M1: 5 cases, 26 key facts, plus the unsupported-number lines metric.

## Results

> ⚠️ **These numbers come from the simulated LLM**, not a real model (see [sandbox/simulated_llm.py](../../sandbox/simulated_llm.py)). By design, it reads only the first 2 days of raw CSV. Its self-critique re-reads the same truncated input, so it shares that blind spot. Its reviser applies exactly the fix hints it is given. These numbers show *mechanisms*, not real LLM performance. Rerun with `--llm anthropic` for real numbers.

Backend: `mock` (simulated LLM)

| Condition | Key facts correct | Cases fully correct | Unsupported-number lines | LLM calls |
|---|---|---|---|---|
| (a) direct | 20/26 (77%) | 2/5 | 11 | 5 |
| (a) direct + self-reflection | 20/26 (77%) | 2/5 | 11 | 10 |
| (a) direct + external feedback | 22/26 (85%) | 2/5 | **0** | 10 |
| (b) workflow | 26/26 (100%) | 5/5 | 0 | 5 |
| (b) workflow + self-reflection | 26/26 (100%) | 5/5 | 0 | 10 |
| (b) workflow + external feedback | 26/26 (100%) | 5/5 | 0 | **5** |
| any condition, real model | not run yet | | | |

How to read the table:
- **Self-reflection changed nothing and doubled the cost.** The critic had no information the generator lacked, so it found "no issues". This is the case where self-reflection can't help.
- **External feedback removed every wrong number** (11 → 0 lines) and fixed the 2 wrong max-HR values. It **did not** recover the 4 missed flags: the checker only verifies what *is* written and can't see what's *missing*.
- **External feedback on the workflow cost 0 extra LLM calls.** The checker passed on the first try, so no revision was needed. Code-based critics are cheap when the draft is already right.

## What I learned

*(First-draft takeaways from building this; edit them into your own words.)*

- **Reflection is only as good as the critic's information.** A self-critic with the same blind spot as the generator adds cost, not accuracy. External feedback works because it brings in *new* ground truth.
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
