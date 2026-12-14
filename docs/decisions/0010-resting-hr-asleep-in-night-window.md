# ADR 0010: Resting heart rate = heart rate while asleep within 00:00–06:00

- **Status:** proposed (2026-12-13), awaiting the student's and professor's approval. It changes the definition in [agent-graph-v1.md](../architecture/agent-graph-v1.md) §2.5 #3a.
- **Setting:** `[rules.cardio] resting_hr_method` in `src/agent/agent.toml` (was `rules.json`). The original definition stays available as `"night_window"`.

## Context
The design defined a day's resting heart rate as the mean of all samples from 00:00 to 06:00 UTC. Implementing `analyze_cardio` on the sandbox showed that this window contains **awake** minutes whenever the patient goes to bed after midnight or wakes before 06:00:

| Patient, night | 00:00–06:00 mean | Mean while asleep | Why |
|---|---|---|---|
| SYN-0003, 3 short nights (bed 02:44–03:44) | 68.9 / 71.1 / 70.9 bpm | 62.0 bpm | awake until ~03:00 |
| SYN-0010, late-night decoy (bed 01:58) | 63.9 bpm | 59.0 bpm | awake until ~02:00 |
| SYN-0009, Tue (woke 05:29) | 66.3 bpm | 65.0 bpm | awake from 05:29 |

The rule `R-RHR-01` (resting HR ≥ baseline + 10 bpm) would then raise **false ELEVATED_RESTING_HR flags on nights that are really just short sleep**. The inflated nights also push the personal baseline up. This conflicts with FR-7's intent (context-aware rules) and with the alert-fatigue goal.

## Options
1. **Whole 00:00–06:00 window** (original design): simple, but inflated by awake minutes.
2. **Whole sleep session:** dilutes genuinely elevated nights. SYN-0006's injected elevation (Thu/Fri 00:00–06:00) drops from 67.9 to 64.2 bpm on Fri and would be missed.
3. **Asleep *and* within 00:00–06:00 (chosen):** only minutes inside a recorded sleep session *and* the night window. It requires ≥ 120 such minutes with ≥ 80% coverage, otherwise `None`, never guessed. If the sleep stream is missing, it falls back to option 1.

## Decision
Option 3 is the default. The metric scope says which method was used (e.g. "6 of 7 days, asleep 00:00-06:00"), so the report is transparent.

## Consequences
- **Positive:**
  - SYN-0003's resting HR is steady at 62 (its true baseline);
  - the decoy night isn't inflated;
  - SYN-0006's real elevation (68.4 / 67.9) is preserved;
  - all 10 dev patients' baselines are within ±2 bpm of the generator's design.
- **Negative:**
  - resting HR now depends on sleep-session data quality;
  - the design-doc example value for SYN-0009 changes from 65.3 to **65.0**, to regenerate in W5-01;
  - the sandbox's `/daily-summary` still uses the plain window, so its `resting_hr_bpm` and the agent's value can differ slightly (the agent uses its own computation).
- **Caveat:** "night = 00:00–06:00 UTC" still assumes UTC = local time (critical-review finding F5).
