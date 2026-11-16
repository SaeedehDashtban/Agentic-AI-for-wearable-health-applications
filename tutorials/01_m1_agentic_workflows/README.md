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

# Optional, with a real model (costs money): pip install anthropic, set LLM_PROVIDER/keys in .env
python tutorials/01_m1_agentic_workflows/run_m1.py --llm anthropic
```

Each run writes its table to `eval/reports/m1_<backend>.md`.

## Results

> ⚠️ **These numbers come from the simulated LLM** ([sandbox/simulated_llm.py](../../sandbox/simulated_llm.py)), not a real model. The simulator follows instructions perfectly but, by design, only "reads" the first two days of raw CSV. That stands in for the known weakness of computing over thousands of raw numbers. These numbers show the *mechanism* and the eval harness; they are **not** evidence about real LLM performance. Rerun with `--llm anthropic` for real numbers.

Backend: `mock` (simulated LLM)

| Condition | Key facts correct | Cases fully correct | Unsupported-number lines | LLM calls |
|---|---|---|---|---|
| (a) direct generation | 20/26 (77%) | 2/5 | 11 | 5 |
| (b) decomposed workflow | 26/26 (100%) | 5/5 | 0 | 5 |
| (a) direct generation, real model | not run yet | | | |
| (b) decomposed workflow, real model | not run yet | | | |

Where (a) fails: it misses the Thursday, Saturday and Sunday episodes and the Friday gap, and reports the wrong max HR in 2 cases. Its 11 unsupported lines are numbers that don't match the full week.

## What I learned

*(First-draft takeaways from building this; edit them into your own words.)*

- **Decomposition moves the hard part out of the LLM.** Once code computes the statistics, the LLM's job shrinks to "copy facts into a format", which is much easier to get right and to check.
- **The workflow costs the same number of LLM calls (1 per case) and a much smaller prompt:** a short JSON fact sheet instead of 2,016 rows.
- **Low autonomy is a feature here.** For a clinical summary, a fixed and auditable sequence of steps is easier to defend than letting the model choose its own process.
- **Build the eval first.** Expected facts that come from the case *design* gave an objective score without hand-grading text. Using a fixed output format is what made the summaries parseable.
- **Eval caveat:** with the simulator, the gap between (a) and (b) is partly built in. The real-model run is the actual experiment.

## How this maps to our project

- **R1** (LLM orchestrates, tools compute numbers): `compute_stats`, `detect_episodes` and `data_quality` in [src/agent/tools/hr_stats.py](../../src/agent/tools/hr_stats.py) are the first real read-only tools of the agent.
- **R2** (single agent, L1 decision support): (b) is exactly this. The output is a draft summary for clinician review, with a disclaimer.
- **R3** (data quality feeds the flags): coverage is step 1, and low coverage becomes a `DATA_GAP` flag.
- **R6** (audit trail): `RunResult.trace` is the start of the per-run audit record.
- **R8** (evaluation): the 5-case eval and the unsupported-number metric are the seed of `eval/`.
