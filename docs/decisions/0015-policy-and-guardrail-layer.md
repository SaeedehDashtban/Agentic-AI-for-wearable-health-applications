# ADR 0015: One declarative policy file, enforced at input, tool-call and output points

- **Status:** proposed (2026-12-14), awaiting the student's and professor's approval. Part of [architecture-v2.md](../architecture/architecture-v2.md) §4.4.

## Context
Prototype 1's governance rules are spread across the code: tool grants and budgets in `registry.py`, forbidden terms in `agent.toml`, scope checks in the tools. They are tested, but a reviewer cannot read them in one place.

Prototype 2 adds untrusted *text* (retrieved passages) to prompts for the first time. The AWS guidance requires guardrails that "validate inputs and outputs to prevent prompt injection" regardless of pattern (p. 28).

## Options
1. Keep rules in code and add injection checks ad hoc.
2. **A typed `policy.toml`, validated by Pydantic and read by three enforcement points.**
3. Cedar policies via `cedarpy`. This mirrors AgentCore Policy, but it is a new language for a handful of rules.
4. An external guardrail framework (NeMo Guardrails, Guardrails AI). Heavier, and it overlaps with our code checks.

## Decision
**Option 2.** `src/agent/policy.toml` has sections `[principals]`, `[[grants]]` (node → tools, budget), `[scopes]` (patient/window; memory n-weeks), `[knowledge]` (lock file, injection patterns, max passages), `[output]` (forbidden terms, kb rules) and `[memory]` (retention).

It is enforced at three points:
- **Input:** at ingest and in `retrieve_context`.
  - Only chunks whose hash is in the lock are used.
  - An injection-pattern scan drops flagged chunks and audits them.
  - The prompt template quotes passages as reference data and says they are not instructions.
- **Tool call:** `ToolRegistry` asks the policy `allow(principal, tool, args)` and audits the decision and the reason.
- **Output:** `guardrail_check` gains `kb_citations` and `kb_numbers`. Forbidden terms move into the policy.

The file is shaped as principal / action / resource, so translating it to Cedar later is mechanical.

## Consequences
- **Positive:**
  - all governance rules sit in one reviewable file, which suits the presentation;
  - injection defence works in layers: lock, scan, quoting, and the fact that the LLM cannot change flags or numbers;
  - every allow or deny is audited.
- **Negative:**
  - the pattern scan is a heuristic and will miss novel injections; the real protection is the lock (we control the corpus) plus output checks;
  - refactoring `ToolRegistry` risks regressions, mitigated by the existing tool tests and the P1-identical-reports check.
- **AWS mapping:** Amazon Bedrock Guardrails; AgentCore Policy (Cedar); AgentCore Gateway Interceptors (guidance pp. 25, 28).
