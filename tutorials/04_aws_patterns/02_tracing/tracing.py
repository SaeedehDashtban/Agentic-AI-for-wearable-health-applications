"""Pattern 2: structured observability with OpenTelemetry spans.

AWS guidance (Governing and architecting the diversity of agentic AI at scale, p. 37):
observability is "end-to-end request tracing across agents, LLMs, tools, and knowledge bases;
performance monitoring ...; cost tracking ...; quality monitoring ...". AgentCore observability
exports in OpenTelemetry format (p. 38).

Here: a three-step weekly-summary workflow (load -> analyze -> write summary with an LLM and a
code guardrail) where every step is a span. One run = one trace. Span attributes carry the
same facts our audit log carries (model, prompt hash, tokens, latency, counts, status), and
NEVER patient values: the tests check that no heart-rate number leaks into a span.
"""

from __future__ import annotations

import hashlib
import json
import re
import time
from collections.abc import Sequence
from pathlib import Path

from opentelemetry.sdk.trace import ReadableSpan, TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor, SpanExporter, SpanExportResult
from opentelemetry.trace import Tracer

from agent.guardrails.number_check import check_summary_numbers
from agent.llm import LLMClient
from agent.tools.hr_stats import build_facts

AGENT_ID = "weekly-summary-agent"
TRACER_NAME = "tutorial.aws_patterns.tracing"

# The ONLY attribute keys a span may carry. Anything else is a bug (and possibly a data leak).
# gen_ai.* names follow the OpenTelemetry GenAI semantic conventions (still marked experimental).
ALLOWED_ATTRIBUTES = {
    "agent.id", "run.id", "patient.id", "run.status",
    "data.rows", "data.days", "data.days_good_coverage",
    "analysis.flag_count",
    "gen_ai.system", "gen_ai.request.model", "gen_ai.usage.input_tokens",
    "gen_ai.usage.output_tokens", "llm.prompt_sha256", "llm.latency_ms", "llm.response_chars",
    "guardrail.issue_count", "guardrail.passed",
}


class StepFailed(RuntimeError):
    """Raised by the demo to show what a failed step looks like in a trace."""


# ---------- exporter: one JSON line per finished span ----------

def span_to_dict(span: ReadableSpan) -> dict:
    ctx, parent = span.get_span_context(), span.parent
    return {
        "name": span.name,
        "trace_id": f"{ctx.trace_id:032x}",
        "span_id": f"{ctx.span_id:016x}",
        "parent_id": f"{parent.span_id:016x}" if parent else None,
        "start_ns": span.start_time,
        "duration_ms": round((span.end_time - span.start_time) / 1e6, 3),
        "status": span.status.status_code.name,          # UNSET | OK | ERROR
        "attributes": dict(span.attributes or {}),
        "events": [{"name": e.name, "attributes": dict(e.attributes or {})} for e in span.events],
    }


class JsonlSpanExporter(SpanExporter):
    """Appends finished spans to a JSONL file: readable, diffable, works offline."""

    def __init__(self, path: Path):
        self.path = path

    def export(self, spans: Sequence[ReadableSpan]) -> SpanExportResult:
        with self.path.open("a") as f:
            for s in spans:
                f.write(json.dumps(span_to_dict(s)) + "\n")
        return SpanExportResult.SUCCESS

    def shutdown(self) -> None:
        pass


def make_tracer(*exporters: SpanExporter) -> tuple[TracerProvider, Tracer]:
    """A local provider (not the global one), so tests can build as many as they like.

    SimpleSpanProcessor exports each span as it ends (fine for a tutorial). Production would use
    BatchSpanProcessor and an OTLP exporter to a collector (Jaeger, Langfuse, AgentCore).
    """
    provider = TracerProvider()
    for exp in exporters:
        provider.add_span_processor(SimpleSpanProcessor(exp))
    return provider, provider.get_tracer(TRACER_NAME)


# ---------- the traced workflow ----------

def summary_prompt(facts: dict) -> str:
    return ("Write the weekly heart-rate summary in the fixed format. Use ONLY these facts.\n"
            f"FACTS = {json.dumps(facts, sort_keys=True)}")


def run_week_traced(rows: list[dict], llm: LLMClient, tracer: Tracer, *, patient_id: str,
                    run_id: str, fail_step: str | None = None) -> str:
    """Load -> analyze -> write summary (+ guardrail). Returns the summary text.

    One trace per run: the root span ``run_week`` and one child span per step. If a step raises,
    ``start_as_current_span`` records the exception on that span and on every parent span and
    sets their status to ERROR, so the failing step is visible in the trace.
    """
    with tracer.start_as_current_span(
        "run_week", attributes={"agent.id": AGENT_ID, "run.id": run_id, "patient.id": patient_id},
    ) as root:
        root.set_attribute("run.status", "failed")   # overwritten below if the run completes

        with tracer.start_as_current_span("load_patient_week") as s:
            _maybe_fail("load_patient_week", fail_step)
            s.set_attribute("data.rows", len(rows))

        with tracer.start_as_current_span("analyze") as s:
            _maybe_fail("analyze", fail_step)
            facts = build_facts(rows)
            s.set_attribute("data.days", facts["days"])
            s.set_attribute("data.days_good_coverage", facts["days_with_good_coverage"])
            s.set_attribute("analysis.flag_count", len(facts["flags"]))

        with tracer.start_as_current_span("write_summary") as s:
            prompt = summary_prompt(facts)
            text = _traced_llm_call(tracer, llm, prompt, fail_step)
            issues = check_summary_numbers(text, facts)          # M2 external-feedback critic
            s.set_attribute("guardrail.issue_count", len(issues))
            s.set_attribute("guardrail.passed", not issues)
            for issue in issues:   # one event per problem; digits masked so no values leak
                s.add_event("guardrail.issue", {"problem": re.sub(r"\d", "#", issue.problem)})

        root.set_attribute("run.status", "ok" if not issues else "needs_revision")
        return text


def _traced_llm_call(tracer: Tracer, llm: LLMClient, prompt: str, fail_step: str | None) -> str:
    with tracer.start_as_current_span("llm_call") as span:
        _maybe_fail("llm_call", fail_step)
        started = time.perf_counter()
        text = llm.complete(prompt)
        call = llm.calls[-1]
        is_gemini = bool(call.model and call.model.startswith("gemini"))
        span.set_attribute("gen_ai.system", "gemini" if is_gemini else "mock")
        span.set_attribute("gen_ai.request.model", call.model or "unknown")
        span.set_attribute("llm.prompt_sha256", hashlib.sha256(prompt.encode()).hexdigest())
        span.set_attribute("llm.latency_ms", round((time.perf_counter() - started) * 1000, 2))
        span.set_attribute("llm.response_chars", len(text))
        if call.prompt_tokens is not None:                    # None for mocks
            span.set_attribute("gen_ai.usage.input_tokens", call.prompt_tokens)
        if call.output_tokens is not None:
            span.set_attribute("gen_ai.usage.output_tokens", call.output_tokens)
        return text


def _maybe_fail(step: str, fail_step: str | None) -> None:
    if step == fail_step:
        raise StepFailed(f"injected failure in {step}")


# ---------- a terminal "waterfall" view of one trace ----------

def waterfall(spans: list[dict]) -> str:
    """Indented tree with durations, like a trace viewer's timeline (text only)."""
    children: dict[str | None, list[dict]] = {}
    for s in sorted(spans, key=lambda s: s["start_ns"]):
        children.setdefault(s["parent_id"], []).append(s)
    lines: list[str] = []

    def walk(parent: str | None, depth: int) -> None:
        for s in children.get(parent, []):
            mark = "  ERROR" if s["status"] == "ERROR" else ""
            keys = ", ".join(f"{k}={v}" for k, v in s["attributes"].items()
                             if k not in {"agent.id", "llm.prompt_sha256"})
            lines.append(f"{'  ' * depth}{s['name']:<{24 - 2 * depth}} {s['duration_ms']:>8.2f} ms"
                         f"{mark}  {keys}")
            walk(s["span_id"], depth + 1)

    walk(None, 0)
    return "\n".join(lines)
