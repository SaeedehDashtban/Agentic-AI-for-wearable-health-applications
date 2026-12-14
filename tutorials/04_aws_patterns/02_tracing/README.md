# Pattern 2: Structured observability with OpenTelemetry tracing

**Source:** AWS Prescriptive Guidance, *Governing and architecting the diversity of agentic AI at scale*, cross-layer concerns, observability (pp. 37–38). See [aws-reference.md](../../../docs/architecture/aws-reference.md).

**Used in our project:** ADR 0014 (OpenTelemetry spans next to the JSONL audit log), week 8.

## Concept

The guidance treats observability as a cross-layer concern. It should give "end-to-end request tracing across agents, LLMs, tools, and knowledge bases", plus performance, cost and quality monitoring and usage analytics (p. 37). For AgentCore it names export "in OpenTelemetry format for interoperability with third-party observability solutions" (p. 38).

**A trace** is the story of one request. It is a tree of **spans**: timed steps, each with **attributes** (key/value facts) and **events** (things that happened inside the step). Our use case maps onto it naturally: **one agent run = one trace, one graph node = one span**.

```mermaid
flowchart LR
    subgraph T["trace (one run)"]
        R["run_week<br/>run.id · patient.id · run.status"] --> L["load_patient_week<br/>data.rows"]
        R --> A["analyze<br/>data.days · analysis.flag_count"]
        R --> W["write_summary<br/>guardrail.passed · issue_count<br/>events: guardrail.issue"]
        W --> C["llm_call<br/>gen_ai.request.model · tokens<br/>llm.latency_ms · llm.prompt_sha256"]
    end
    T --> E1[("JSONL file<br/>(default, offline)")]
    T --> E2["Console exporter<br/>(--console)"]
    T -.-> E3["OTLP → Jaeger / Langfuse<br/>(week 8+, not in this tutorial)"]
```

**What the example shows:**

| Run | What happens | What the trace shows |
|---|---|---|
| `run-good` | Normal run | All spans OK, `run.status=ok`, `guardrail.passed=True` |
| `run-sloppy` | The (mock) LLM writes the wrong maximum heart rate | The M2 number checker catches it: `guardrail.passed=False`, one `guardrail.issue` event, `run.status=needs_revision` |
| `run-failing` | `analyze` raises | `analyze` and `run_week` are **ERROR** with the exception recorded; the later steps never start |

**Privacy rule:** spans describe the run, never the patient's values.
- Attributes come from a fixed allowlist (`ALLOWED_ATTRIBUTES`).
- The prompt is stored as a SHA-256 hash, not as text.
- Guardrail events mask digits.
- A test fails if any heart-rate value or the summary text appears in any span. This is the same rule as our audit log, which "never stores returned data".

**Why spans and an audit log both exist** (ADR 0014):
- The audit log is the compliance record: append-only and simple.
- Spans are for analysis and viewing (timelines, latency, errors), in a standard format that tools and AWS understand.

## How to run

From the repo root, with the venv active:

```bash
python tutorials/04_aws_patterns/02_tracing/run_tracing.py                       # 3 traces, waterfall view
python tutorials/04_aws_patterns/02_tracing/run_tracing.py --out /tmp/spans.jsonl --console
python tutorials/04_aws_patterns/02_tracing/run_tracing.py --llm gemini          # first run uses real Gemini
pytest tutorials/04_aws_patterns/02_tracing                                      # 10 tests, offline
```

Expected output (abridged; your trace ids and timings will differ):

```
trace 27d2728f0f17…  run=run-good  status=ok
run_week                    22.63 ms  run.id=run-good, patient.id=SYN-T01, run.status=ok
  load_patient_week          0.01 ms  data.rows=2016
  analyze                   21.39 ms  data.days=7, data.days_good_coverage=6, analysis.flag_count=2
  write_summary              0.59 ms  guardrail.issue_count=0, guardrail.passed=True
    llm_call                 0.05 ms  gen_ai.system=mock, gen_ai.request.model=mock, ...

trace 9cc3767893a7…  run=run-failing  status=failed
run_week                     1.11 ms  ERROR  run.id=run-failing, patient.id=SYN-T01, run.status=failed
  load_patient_week          0.00 ms  data.rows=2016
  analyze                    0.66 ms  ERROR
```

**Exercise:** open the JSONL file and find the `exception` event on the failing `analyze` span. Then check that `parent_id` links every span to its parent: that link is how viewers draw the tree.

## Design notes

- **Local `TracerProvider`, not the global one.** The OTel global can be set only once per process, and tests need a fresh provider each time.
- **`SimpleSpanProcessor`** exports each span when it ends, which suits a tutorial. Production would use `BatchSpanProcessor` with an OTLP exporter to a collector.
- **`gen_ai.*` attribute names** follow the OpenTelemetry GenAI semantic conventions, which are still marked experimental. Our own names (`llm.*`, `guardrail.*`, `analysis.*`) cover what those conventions do not.
- **Token counts are attributes only when the provider reports them.** Mocks report none, and Gemini reports usage metadata.
- **`patient.id` is a synthetic id.** With real data it would be a pseudonymous key, and the CLAUDE.md rules forbid real data anyway.

## Mapping to AWS (for presentations)

| This tutorial | AWS-native (guidance) |
|---|---|
| OTel spans + exporters | Amazon Bedrock AgentCore observability (OpenTelemetry export) (p. 38) |
| waterfall / trace viewer | Amazon CloudWatch dashboards; Amazon OpenSearch Service for log analytics (p. 38) |
| `run.status` / guardrail events → alerting | Amazon EventBridge "event-driven alerting" (p. 38) |
| token attributes → cost | AWS Cost Explorer and AWS Budgets (p. 38) |
| open-source viewer | LangFuse, named in the guidance as an open-source option (p. 25) |
