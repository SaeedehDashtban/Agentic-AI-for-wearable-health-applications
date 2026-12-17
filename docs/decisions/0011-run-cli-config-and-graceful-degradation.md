# ADR 0011: One config file, a run/review CLI, and graceful degradation

- **Status:** proposed (2026-12-13), awaiting the student's and professor's approval. It implements [agent-graph-v1.md](../architecture/agent-graph-v1.md) §2.9 (routing) and ADR 0009 (human review checkpoint).

## Context
The full graph needed three things that the design left open:
1. where model name, temperature and thresholds live;
2. how a run is started and how the human-review "interrupt" is resumed;
3. what happens when the LLM or the data API is down.

## Decision
1. **One TOML file, `src/agent/agent.toml`**, replaces `rules.json` and the constants in `config.py`:
   - sections: `[llm]` (provider, model, fallback models, temperature, retries, timeouts), `[agent]` (tool-call budget, narrative attempts, question limit), `[technohealth]`, `[rules.*]` (every threshold) and `[guardrails]` (forbidden terms);
   - why TOML: it is in the standard library (`tomllib`, Python 3.11) and allows comments, so every threshold can say which rule uses it;
   - `--config other.toml` (or `AGENT_CONFIG`) swaps the whole file for an experiment;
   - Pydantic still validates the thresholds, so a bad value fails at start-up.
2. **Two commands:**
   - `python -m agent.run --patient P001 --week 2026-W10 --out reports/` runs the graph and stops at `human_review`. It writes `report.json`, `report.md`, `run_summary.json` and `trace/` (audit log, full LLM prompts and replies, state checkpoint without raw rows).
   - `python -m agent.review --run-dir … --decision … --reviewer NAME` resumes from that checkpoint and finalizes the report.

   The "interrupt" is therefore a checkpoint on disk, not a waiting process (ADR 0009).
3. **Graceful degradation:**

   | Failure | Behaviour | Exit |
   |---|---|---|
   | Data API down, or patient unknown | Run fails cleanly; no report; trace and summary saved; hint printed (start Docker or use `--local`) | 2 |
   | Patient id or week out of scope | `scope_gate` fails before any data is read | 2 |
   | LLM key missing | Warning; run continues with no LLM (template narrative, no `investigate`) | 0 |
   | LLM fails mid-run (after the wrapper's retries and model fallback) | Circuit breaker: no more LLM calls this run; `investigate` keeps what it has; template narrative | 0 |
   | LLM narrative fails the guardrail | Retry with the guardrail's issues as feedback, up to `max_narrative_attempts` = 3 in total, then template narrative | 0 |
   | Template narrative or report structure fails the guardrail | Run fails: this is a bug, never shown to a clinician | 2 |

   The template narrative is built from report facts only, and a test checks that it passes the guardrail for all 10 development patients.

## Consequences
- **Positive:**
  - a report always reaches the clinician unless the data itself is unavailable;
  - every routing decision is in the audit log (`route` events), so a run can be explained afterwards;
  - thresholds change without code changes.
- **Negative:**
  - a degraded run looks like a normal one apart from `narrative_source: fallback` and a warning, so the evaluation must report how often it happens;
  - reviewer edits are checked (schema, forbidden terms, numbers), but problems are only warnings, because the reviewer has final authority.

## Amendment (2026-12-16): retry dropped connections

**Context.** During the Prototype 2 Gemini evaluation, 5 runs fell back to the template narrative. None of them was a Gemini failure: the laptop slept mid-request, and when it woke the connection was gone (httpx `RemoteProtocolError: Server disconnected without sending a response`). The wrapper retried only HTTP 429/503/504, so one dropped connection degraded the whole run.

**Decision.** `src/agent/llm.py` also retries connection-level errors (`httpx.TransportError`: dropped, refused, timed out) with the same exponential backoff and attempt limit. Unlike 429/503/504, a connection error puts no model in cooldown and triggers no fallback to another model, because it says nothing about the model's availability.

**Consequences.** Fewer avoidable template fallbacks. A truly unreachable network now costs up to `retry_max_attempts` tries before the fallback (worst case several minutes with the 300 s request timeout). Long evaluation runs on a laptop should still keep it awake (`caffeinate -i` on macOS).
