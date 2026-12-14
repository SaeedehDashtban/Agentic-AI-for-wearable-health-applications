# Tutorial M1: Agentic workflows on heart-rate data

DeepLearning.AI *Agentic AI*, Module 1 (agentic workflows, degrees of autonomy, task decomposition, evals). The ideas are reimplemented on our own use case; no course lab code is used.

## Concept

**Task:** summarize one week of a synthetic patient's heart-rate data (2,016 five-minute samples) for a clinician. The output uses a fixed format: resting, average and max HR; flags for high-HR or low-HR episodes and data gaps; data quality; and a disclaimer.

The same task, built two ways:

| | (a) Direct generation | (b) Decomposed workflow |
|---|---|---|
| How | One prompt holding all 2,016 raw readings → one LLM answer | 4 fixed steps: 1 data quality (code) → 2 statistics (code tool) → 3 flag episodes and gaps (code tool) → 4 write summary (LLM, from a JSON fact sheet) |
| Who computes numbers | The LLM, by reading raw data | Python. The LLM only copies them into prose |
| Place on the autonomy spectrum | **Not agentic.** A single call; the model decides nothing about process. | **Agentic workflow, low autonomy.** The developer fixes the steps, their order and the tools; the LLM only does the last step. (High autonomy, where the LLM chooses tools and steps, comes in Module 3.) |
| Audit trail | Prompt in, text out | A trace entry for every step (design requirement R6) |

```mermaid
flowchart LR
    subgraph A["(a) Direct generation"]
        D1["2,016 raw readings<br/>+ instructions"] --> L1["LLM"] --> S1["Summary"]
    end
    subgraph B["(b) Decomposed workflow"]
        D2["Raw readings"] --> Q["1. data_quality<br/>(code)"] --> C["2. compute_stats<br/>(code)"] --> F["3. detect_flags<br/>(code)"] --> J["Fact sheet<br/>(JSON)"] --> L2["4. LLM writes<br/>summary"] --> S2["Summary"]
    end
```

## Eval

The cases live in [eval/cases/hr_week_cases.json](../../eval/cases/hr_week_cases.json). There are 5 synthetic weeks:
- a normal week;
- a Thursday high-HR episode;
- a Saturday-night low-HR episode;
- a Tuesday non-wear gap;
- a mixed week (Mon and Sun episodes plus a Fri gap).

Each case has **expected key facts** taken from how the week was *designed* (its baseline resting HR and injected events), not from our own stats tool:
- resting HR within ±3;
- max HR within ±5 (or below 130);
- the expected flag present on the right day;
- no false flags;
- the disclaimer present.

That makes 26 facts in total. A second metric, **unsupported-number lines**, counts lines whose numbers don't match the true data, measured by the number checker from M2. It is a hallucination proxy.

## How to run

From the repo root, with the venv active:

```bash
python tutorials/01_m1_agentic_workflows/run_m1.py           # offline, simulated LLM (default)
pytest tutorials/01_m1_agentic_workflows                     # tests, offline

# With the real Gemini API (free tier; needs GEMINI_API_KEY in .env)
python tutorials/01_m1_agentic_workflows/run_m1.py --llm gemini

# Clean comparison: one pinned model for every call (add --model NAME to choose it)
python tutorials/01_m1_agentic_workflows/run_m1.py --llm gemini --no-fallback
```

The report records which model answered each case, in a **Models used** column and in the per-case detail.

**LLM:** we use **Google Gemini** through the official `google-genai` SDK. The model is set in one place, [src/agent/config.py](../../src/agent/config.py) (`gemini-3.6-flash`, a free-tier Flash model; falls back to `gemini-3.5-flash-lite` if overloaded), or overridden with `LLM_MODEL` in `.env`. All calls go through the single wrapper in [src/agent/llm.py](../../src/agent/llm.py):
- Transient errors (429 rate limit, 503 overloaded, 504 deadline) are retried with exponential backoff, then fall back to the next model.
- Tutorial runs space calls at least 6 s apart to stay under free-tier per-minute limits.
- Tests never call the API.

A Gemini run makes 10 calls, so expect about 1 minute.

Each run writes its table to `eval/reports/m1_<backend>.md`.

## Results

### Real model: Gemini (`gemini-3.6-flash`, run 2026-11-15)

| Condition | Key facts correct | Cases fully correct | Unsupported-number lines | LLM calls |
|---|---|---|---|---|
| (a) direct generation | 26/26 (100%) | 5/5 | 1 | 5 |
| (b) decomposed workflow | 26/26 (100%) | 5/5 | 0 | 5 |

The full run took about 8 minutes, mostly the large direct-generation prompts. The report is saved in `eval/reports/m1_gemini.md`.

**Reading it honestly:**
- On this small eval, Gemini got every key fact right *even with direct generation*.
- The only difference: direct generation produced **1 line whose numbers don't match the data**, against 0 for the workflow. That's a small, single-run difference; with one run per case we can't tell whether it's consistent.
- Our 5 cases are easy for a strong model: clear injected events, generous tolerances. To separate (a) from (b), the eval needs harder cases: more subtle events, longer periods, more signals, or stricter number checks.

### Simulated LLM (offline, for tests and the mechanism)

> ⚠️ The simulator ([sandbox/simulated_llm.py](../../sandbox/simulated_llm.py)) only "reads" the first two days of raw CSV by design, so the gap below is **built in**. It does not predict real-model behaviour, as the Gemini run above shows.

| Condition | Key facts correct | Cases fully correct | Unsupported-number lines | LLM calls |
|---|---|---|---|---|
| (a) direct generation | 20/26 (77%) | 2/5 | 11 | 5 |
| (b) decomposed workflow | 26/26 (100%) | 5/5 | 0 | 5 |

## What I learned

*(First-draft takeaways from building this; edit them into your own words.)*

- **Decomposition moves the hard part out of the LLM.** Once code computes the statistics, the LLM's job shrinks to "copy facts into a format", which is much easier to get right and to check.
- **The workflow costs the same number of LLM calls (1 per case) and a much smaller prompt:** a short JSON fact sheet instead of 2,016 rows.
- **Low autonomy is a feature here.** For a clinical summary, a fixed and auditable sequence of steps is easier to defend than letting the model choose its own process.
- **Build the eval first.** Expected facts that come from the case *design* gave an objective score without hand-grading text. Using a fixed output format is what made the summaries parseable.
- **Real models can beat your assumptions.** Gemini handled 2,016 raw readings well on these cases, so the simulator's built-in weakness was too pessimistic. The workflow's advantage on this eval is smaller than expected (1 vs 0 unsupported-number lines). Its other advantages still hold: a much smaller prompt, much faster runs, every number traceable to code, and an audit trail. Those matter for a clinical tool even when accuracy ties.
- **An eval that every condition aces can't tell them apart.** The next step is harder cases. A mocked result is not a substitute for a real run.

## How this maps to our project

- **R1** (LLM orchestrates, tools compute numbers): `compute_stats`, `detect_episodes` and `data_quality` in [src/agent/tools/hr_stats.py](../../src/agent/tools/hr_stats.py) are the first real read-only tools of the agent.
- **R2** (single agent, L1 decision support): (b) is exactly this. The output is a draft summary for clinician review, with a disclaimer.
- **R3** (data quality feeds the flags): coverage is step 1, and low coverage becomes a `DATA_GAP` flag.
- **R6** (audit trail): `RunResult.trace` is the start of the per-run audit record.
- **R8** (evaluation): the 5-case eval and the unsupported-number metric are the seed of `eval/`.
