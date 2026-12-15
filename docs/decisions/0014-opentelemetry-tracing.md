# ADR 0014: OpenTelemetry spans next to the JSONL audit log

- **Status:** accepted and implemented (2026-12-14). Part of [architecture-v2.md](../architecture/architecture-v2.md) §4.3.

> **Implemented (2026-12-14):**
> - `src/agent/tracing.py` creates one trace per run (run → node → tool / retrieval / LLM spans) and writes it to `trace/spans.jsonl` with a file exporter. A local provider is used, never the global one.
> - Attribute keys come from an allowlist. Retrievals carry chunk ids and scores; LLM spans carry model, tokens and latency.
> - The registry writes one `retrieval` audit event per knowledge lookup (who, what, which collection, results).
> - `src/agent/trace_view.py` renders `trace.html` and `trace.md`, which `agent.run` writes automatically.
> - Not done: the OTLP/Jaeger exporter (optional `observability` profile).

## Context
Each run writes `trace/audit.jsonl` and `llm_calls.jsonl`. These are complete and reconstructable (R6), but they are flat files: there is no timeline view and no standard format. The CLAUDE.md tech defaults name tracing (LangSmith/OpenTelemetry), and the AWS guidance asks for "end-to-end request tracing across agents, LLMs, tools, and knowledge bases" (p. 37).

## Options
1. Replace the audit log with spans.
2. **Add spans and keep the audit log.**
3. LangSmith (a hosted SaaS: traces leave the machine).
4. Langfuse self-hosted (named in the guidance, p. 25; several services to run).

## Decision
**Option 2.**
- **Instrumentation:** the OpenTelemetry Python SDK, with one trace per run and spans for each node, tool call, LLM call, retrieval and memory read.
- **Attributes:** the same fields as the audit, plus `principal.*` (ADR 0016). No patient data.
- **Exporters:**
  - a file exporter by default, so offline tests and CI work;
  - OTLP to Jaeger through an optional `observability` profile in docker-compose;
  - Langfuse stays an option, because the OTLP export is the same.
- **Test:** every audit event has a corresponding span.

## Consequences
- **Positive:**
  - a standard format that maps directly to AgentCore observability's OpenTelemetry export;
  - a timeline view for the demo;
  - no data leaves the machine.
- **Negative:**
  - two records of the same run; the audit log stays the authority for compliance and the spans are for analysis;
  - a new dependency (`opentelemetry-sdk`, `opentelemetry-exporter-otlp`).
- **AWS mapping:** AgentCore observability (OpenTelemetry); Amazon CloudWatch (guidance p. 38).
