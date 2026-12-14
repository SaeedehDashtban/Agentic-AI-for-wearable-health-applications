# ADR 0009: Human-in-the-loop placement: one review gate at the end, after automated guardrails

- **Status:** proposed (2026-12-13)
- **Context documents:** [agent-graph-v1.md](../architecture/agent-graph-v1.md) §1.1 (L1 autonomy), §2.5 (`human_review`, `finalize`), §5 (F8, F9); CLAUDE.md rule 2

## Context
CLAUDE.md rule 2 requires a human-review step for every output. The literature describes several control points:
- [2] §3.4 proposes pre-execution gates, mid-execution checkpoints and post-execution review, scaled to risk;
- [1] distinguishes human-in-the-loop (approval) from human-on-the-loop (supervision).

Our agent is at **L1 decision support**: it takes **no actions**, and its only output is a draft report. The question is *where* a human should be in the graph.

## Options
1. **Gate at the end only (chosen):** the human reviews the finished, guardrail-checked draft and accepts, edits or rejects it.
2. **Gates mid-pipeline as well:** e.g. a human confirms the detected anomalies before the narrative is written, or approves each LLM tool request.
3. **Human-on-the-loop:** reports are released automatically and a human audits samples afterwards.

| Criterion | **1 (end)** | 2 (mid + end) | 3 (on the loop) |
|---|---|---|---|
| Satisfies rule 2 (every output reviewed) | ✅ | ✅ | ❌ |
| Matches L1 (no actions to approve) | ✅ | 🟠 gates guard things that have no external effect | ❌ |
| Reviewer workload | 🟢 one review per patient-week | 🔴 two or more interruptions per run | 🟢 low |
| The reviewer sees everything in context | ✅ full report + evidence | 🟠 partial views | – |
| Protects against unsafe text | ✅ guardrails first, human last | ✅ | ❌ |
| Easy to implement in plain Python | ✅ checkpoint + `submit_review` | 🟠 several pause points | ✅ |

## Decision
- **One human gate at the end,** placed **after** the automated guardrails, so the reviewer never sees a report that failed a deterministic check.
- **Nothing leaves draft status without a named reviewer.** The JSON Schema enforces this: `reviewed`/`rejected` requires `reviewed_by` and a decision.
- **Mid-pipeline control is automated, not human:**
  - `scope_gate` acts as the pre-execution gate;
  - the tool allowlist and budget in `investigate` act as mid-execution checkpoints;
  - the guardrail retry loop is the automated post-generation check.
- **Reviewer edits** (`accepted_with_edits`) are re-checked for schema and forbidden terms. Warnings are **shown to the reviewer and logged**, but don't block: the clinician has final authority (finding F8).
- **The pause is a checkpoint, not a running process:** the run ends as `awaiting_review`, and `submit_review(run_id, decision)` resumes it at `finalize`.

## Consequences
- **Positive:** satisfies rule 2 with the least reviewer burden; the reviewer sees the complete picture with evidence; simple to build and test.
- **Negative:**
  - a wrong anomaly isn't caught until the end;
  - there's no review UI in P1 (CLI + Markdown, F9);
  - a reviewer could accept a report without reading it; the audit log records the time between opening and deciding, as a weak signal.
- **Revisit when:** the agent gets any action capability (e.g. sending alerts). Then a pre-execution human gate for that action becomes mandatory ([2] §3.4, [1] Table V).
