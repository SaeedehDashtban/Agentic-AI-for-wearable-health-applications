"""Per-run tracing with OpenTelemetry spans (ADR 0014, implemented 2026-12-14).

One run = one trace: ``run_week`` → one span per node → child spans for tool calls (including
retrievals, with chunk ids and scores) and LLM calls (model, tokens, latency). Spans are written to
``<run_dir>/trace/spans.jsonl``; ``python -m agent.trace_view`` turns them into an HTML/Markdown
viewer. The JSONL audit log stays the compliance record; spans are for analysis and showing.

Privacy (same rule as the audit log): spans describe the run, never patient values. Attribute keys
come from an allowlist; values are ids, counts, durations, model names, query texts built by code
from anomaly types and rule ids, and retrieved chunk ids / scores.

``NullTracer`` has the same interface and does nothing: tests and library calls without a run
directory are unchanged.
"""

from __future__ import annotations

import json
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from pathlib import Path

ALLOWED_PREFIXES = ("run.", "node.", "tool.", "retrieval.", "llm.", "gen_ai.", "agent.")


def _clean(attrs: dict) -> dict:
    out = {}
    for k, v in attrs.items():
        if v is None or not k.startswith(ALLOWED_PREFIXES):
            continue
        if isinstance(v, list | tuple):
            v = [x for x in v if x is not None]
            if not v:
                continue
            v = [str(x) for x in v] if not all(isinstance(x, int | float) for x in v) else list(v)
        elif not isinstance(v, str | bool | int | float):
            v = str(v)
        out[k] = v
    return out


class _NullSpan:
    def set(self, **attrs) -> None:
        pass

    def event(self, name: str, **attrs) -> None:
        pass

    def error(self, message: str) -> None:
        pass


class NullTracer:
    """No-op tracer (default)."""

    enabled = False

    @contextmanager
    def span(self, name: str, **attrs) -> Iterator[_NullSpan]:
        yield _NullSpan()

    def shutdown(self) -> None:
        pass


class _Span:
    def __init__(self, otel_span):
        self._s = otel_span

    def set(self, **attrs) -> None:
        for k, v in _clean(attrs).items():
            self._s.set_attribute(k, v)

    def event(self, name: str, **attrs) -> None:
        self._s.add_event(name, _clean(attrs))

    def error(self, message: str) -> None:
        from opentelemetry.trace import Status, StatusCode

        self._s.set_status(Status(StatusCode.ERROR, message[:200]))


def _span_dict(span) -> dict:
    ctx, parent = span.get_span_context(), span.parent
    return {
        "name": span.name,
        "trace_id": f"{ctx.trace_id:032x}",
        "span_id": f"{ctx.span_id:016x}",
        "parent_id": f"{parent.span_id:016x}" if parent else None,
        "start_ns": span.start_time,
        "end_ns": span.end_time,
        "duration_ms": round((span.end_time - span.start_time) / 1e6, 3),
        "status": span.status.status_code.name,
        "attributes": dict(span.attributes or {}),
        "events": [{"name": e.name, "attributes": dict(e.attributes or {})} for e in span.events],
    }


class RunTracer:
    """OpenTelemetry tracer for one run, exporting finished spans to a JSONL file."""

    enabled = True

    def __init__(self, path: Path):
        from opentelemetry.sdk.trace import TracerProvider
        from opentelemetry.sdk.trace.export import (
            SimpleSpanProcessor,
            SpanExporter,
            SpanExportResult,
        )

        self.path = path
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("")                       # one file per run

        class _Jsonl(SpanExporter):
            def export(self, spans: Sequence) -> SpanExportResult:
                with path.open("a", encoding="utf-8") as f:
                    for s in spans:
                        f.write(json.dumps(_span_dict(s), default=str) + "\n")
                return SpanExportResult.SUCCESS

            def shutdown(self) -> None:
                pass

        # A local provider (never the global one): runs and tests do not interfere.
        self._provider = TracerProvider()
        self._provider.add_span_processor(SimpleSpanProcessor(_Jsonl()))
        self._tracer = self._provider.get_tracer("agentic-health.agent")

    @contextmanager
    def span(self, name: str, **attrs) -> Iterator[_Span]:
        with self._tracer.start_as_current_span(name, attributes=_clean(attrs)) as s:
            yield _Span(s)

    def shutdown(self) -> None:
        self._provider.shutdown()


def load_spans(path: Path) -> list[dict]:
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()]
