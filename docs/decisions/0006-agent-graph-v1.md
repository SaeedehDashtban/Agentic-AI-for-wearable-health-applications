# ADR 0006: Agent graph v1: deterministic detection, bounded LLM tool use, external-feedback loop

- **Status:** proposed (2026-12-13), awaiting the student's approval
- **Context documents:** [agent-graph-v1.md](../architecture/agent-graph-v1.md) §1 (requirements), §2 (graph)

## Context
The agent turns one synthetic patient-week (about 40k one-minute rows plus sleep, medications and coverage) into a clinician-facing draft report. Requirements:
- numbers computed by code (R1/FR-4);
- hard rules that the LLM can't override (R5/FR-5);
- evidence for every claim (FR-8);
- no diagnosis (rule 2);
- human review (FR-13);
- ≤ 10 LLM calls per run.

The supervisor's suggested pipeline was the starting point.

## Decision
1. **A fixed pipeline of single-purpose nodes (M1 task decomposition).** The order is decided by us, not the LLM: scope gate → fixed loader → data quality → independent domain analyzers → one rule-based detector → bounded investigation → code-assembled report → LLM narrative → guardrail → human review → finalize.
2. **All detection is deterministic,** in one rule registry with ids and documented (illustrative) thresholds. Analyzers compute metrics and baselines but don't decide anomalies, because the important rules need several domains at once (e.g. heart rate *and* steps).
3. **The LLM is used in exactly two nodes:**
   - `investigate`: **M3 tool use** over 4 allowlisted read-only tools, with patient and window injected by code, ≤ 4 calls; it may add observations and questions but never anomalies;
   - `write_narrative`: narrative fields only.
4. **Reflection with external feedback (M2):** a deterministic guardrail sends structured issues back to the writer, at most 2 retries, then template text. **Self-reflection is excluded**, because our Gemini M2 run showed it adding errors.
5. **Human review = checkpoint and stop.** The run ends as `awaiting_review`, and a separate `submit_review` entry point finalizes it. No framework "interrupt".
6. **Provider-neutral tool protocol** (JSON in the reply, validated by code) rather than native function calling. It works the same with the mock LLM and Gemini.

## Alternatives considered
- **Re-run analyzers when the guardrail fails** (suggested): rejected. Deterministic analyzers give the same output, and the errors the guardrail catches are in the narrative.
- **An LLM per domain, or an LLM detector:** rejected. It's more cost and latency, the numbers can't be trusted (M1/M2), and it breaks R5.
- **A free-form cross-domain reasoner:** rejected in favour of bounded tool use that can't change anomalies.
- **LangGraph** (interrupts, parallel branches): rejected per CLAUDE.md (plain Python). Parallelism isn't needed at this data size.
- **Native Gemini function calling:** deferred. It's possible later without changing the node contract.

## Consequences
- **Positive:**
  - Detection is testable without an LLM.
  - A complete, guardrail-passing report exists even with `llm_enabled=False` (an offline baseline and graceful degradation).
  - Every number traces to a tool call.
  - The LLM budget is ≤ 8 calls.
- **Negative:**
  - The quality of detection is capped by the hand-written rules.
  - The LLM adds narrative and context, not detection.
  - Rules and generator come from the same team (circularity), which a held-out cohort and decoys only partly mitigate.
- **Follow-ups:**
  - remove generator parameters from the v0 patient endpoint (FR-6);
  - extend the number checker to report JSON;
  - extend the eval to the 9 flag types and a held-out cohort.
