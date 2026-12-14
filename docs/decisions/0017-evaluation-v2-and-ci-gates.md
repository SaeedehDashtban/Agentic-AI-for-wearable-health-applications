# ADR 0017: Evaluation v2 and CI gates (eval regression, secret scan, dependency audit)

- **Status:** proposed (2026-12-14), awaiting the student's and professor's approval. Part of [architecture-v2.md](../architecture/architecture-v2.md) §4.6.

## Context
The P1 harness (`agent_eval`) measures detection, guardrails, latency and tokens, but it runs only by hand. Prototype 2 adds retrieval, grounding, injection risk and memory, which have no metrics yet.

The design promised "no secrets in repo (CI)" (v1 §1.5), but no CI check enforces it: the real key reached `.env.example` locally twice and was caught by hand. The gap analysis marks the eval gate and secret scanning as must.

## Options
1. Keep evaluation manual and add metrics.
2. **Add metrics and gate CI on the offline condition A**, which is deterministic, about 0.3 s per patient and costs $0.
3. Gate on condition B (real Gemini). Non-deterministic and rate-limited: unsuitable for CI.

## Decision
**Option 2.**
- **New metrics:**
  - retrieval precision@k and recall@k against gold labels written *before* tuning, plus a no-filter ablation;
  - kb citation validity, kb-number violations and reference-note coverage;
  - injection block rate on a red-team fixture;
  - memory correctness, rejected weeks never used, and cross-patient reads denied;
  - a P1-vs-P2 regression check: detection P/R/F1 must be identical.
- **CI gates**, after ruff and pytest:
  1. `gitleaks` secret scan;
  2. `pip-audit`;
  3. `python -m agent_eval run --condition A --gate eval/gates.toml`, with thresholds pinned to the v0.1 release baseline and zero tolerance for guardrail violations, invalid citations and successful injections.
- **Condition B** (Gemini pinned) runs once, by hand, for the final report.

## Consequences
- **Positive:**
  - regressions in detection or grounding fail the build;
  - secrets are blocked before they reach GitHub;
  - P2's "does no harm to P1" claim is checked automatically.
- **Negative:**
  - gate thresholds must be updated on purpose when detection legitimately changes, which needs a documented baseline bump;
  - gold labels are written by us, so retrieval numbers measure agreement with our own labels, a stated limitation;
  - `pip-audit` can fail on upstream advisories unrelated to our code, so exceptions are allowed only with a justification comment.
- **AWS mapping:** AgentCore Evaluations; Amazon Bedrock Evaluations (guidance pp. 24–25).
