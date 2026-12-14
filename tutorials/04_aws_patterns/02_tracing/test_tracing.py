"""Pattern 2 tests: one trace per run, nesting, visible errors, no patient values in spans."""

import json
import re

import pytest
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from opentelemetry.trace import StatusCode
from tracing import (
    ALLOWED_ATTRIBUTES,
    JsonlSpanExporter,
    StepFailed,
    make_tracer,
    run_week_traced,
    span_to_dict,
    waterfall,
)

from agent.llm import MockLLM
from agent.prompts.hr_summary import render_summary
from sandbox.synthetic_hr import Event, WeekSpec, generate_week

ROWS = generate_week(WeekSpec(seed=4, events=(Event("high_hr", 2, 10, 40, 150),)))


def good(prompt):
    return render_summary(json.loads(prompt.split("FACTS = ", 1)[1]))


def sloppy(prompt):
    return re.sub(r"Max HR: \d+", "Max HR: 118", good(prompt))


@pytest.fixture
def traced():
    exporter = InMemorySpanExporter()
    _, tracer = make_tracer(exporter)

    def run(responder=good, fail_step=None, run_id="run-1"):
        return run_week_traced(ROWS, MockLLM(responder), tracer, patient_id="SYN-T01",
                               run_id=run_id, fail_step=fail_step)

    return run, exporter


def spans_by_name(exporter):
    return {s.name: s for s in exporter.get_finished_spans()}


def test_one_trace_with_nested_steps(traced):
    run, exporter = traced
    run()
    spans = spans_by_name(exporter)
    assert set(spans) == {"run_week", "load_patient_week", "analyze", "write_summary", "llm_call"}
    assert len({s.context.trace_id for s in spans.values()}) == 1           # one run = one trace
    root = spans["run_week"]
    assert root.parent is None
    for step in ("load_patient_week", "analyze", "write_summary"):
        assert spans[step].parent.span_id == root.context.span_id
    assert spans["llm_call"].parent.span_id == spans["write_summary"].context.span_id


def test_attributes_describe_the_run(traced):
    run, exporter = traced
    run()
    spans = spans_by_name(exporter)
    assert spans["run_week"].attributes["run.status"] == "ok"
    assert spans["analyze"].attributes["analysis.flag_count"] == 1
    llm = spans["llm_call"].attributes
    assert llm["gen_ai.request.model"] == "mock" and len(llm["llm.prompt_sha256"]) == 64
    assert "gen_ai.usage.input_tokens" not in llm                           # mocks report none
    assert spans["write_summary"].attributes["guardrail.passed"] is True


def test_guardrail_issue_becomes_span_event(traced):
    run, exporter = traced
    run(responder=sloppy)
    spans = spans_by_name(exporter)
    ws = spans["write_summary"]
    n_issues = ws.attributes["guardrail.issue_count"]
    assert ws.attributes["guardrail.passed"] is False and n_issues >= 1
    assert [e.name for e in ws.events] == ["guardrail.issue"] * n_issues
    assert spans["run_week"].attributes["run.status"] == "needs_revision"


@pytest.mark.parametrize("step", ["load_patient_week", "analyze", "llm_call"])
def test_failed_step_is_error_and_propagates(traced, step):
    run, exporter = traced
    with pytest.raises(StepFailed):
        run(fail_step=step)
    spans = spans_by_name(exporter)
    assert spans[step].status.status_code == StatusCode.ERROR
    assert any(e.name == "exception" for e in spans[step].events)       # exception recorded
    assert spans["run_week"].status.status_code == StatusCode.ERROR
    assert spans["run_week"].attributes["run.status"] == "failed"


def test_two_runs_two_traces(traced):
    run, exporter = traced
    run(run_id="a")
    run(run_id="b")
    roots = [s for s in exporter.get_finished_spans() if s.parent is None]
    assert [r.attributes["run.id"] for r in roots] == ["a", "b"]
    assert roots[0].context.trace_id != roots[1].context.trace_id


def test_no_patient_values_in_spans(traced):
    """Privacy: only allowlisted keys; numbers are counts or timings; no heart-rate value or
    summary text in any string attribute or event.

    (Span ids, hashes and durations are not searched: a duration of 0.153 ms is not a leak of
    153 bpm, and matching inside them made an earlier version of this test flaky.)"""
    run, exporter = traced
    text = run(responder=sloppy)
    bpm_values = {str(r["bpm"]) for r in ROWS if r["bpm"] is not None and r["bpm"] >= 100}
    numeric_ok = {"data.rows", "data.days", "data.days_good_coverage", "analysis.flag_count",
                  "llm.latency_ms", "llm.response_chars", "gen_ai.usage.input_tokens",
                  "gen_ai.usage.output_tokens", "guardrail.issue_count"}
    for span in exporter.get_finished_spans():
        attrs = dict(span.attributes)
        assert set(attrs) <= ALLOWED_ATTRIBUTES, span.name
        for key, value in attrs.items():
            if isinstance(value, int | float) and not isinstance(value, bool):
                assert key in numeric_ok, f"{span.name}: unexpected numeric attribute {key}"
        strings = [v for k, v in attrs.items() if isinstance(v, str) and k != "llm.prompt_sha256"]
        strings += [str(v) for e in span.events for v in (e.attributes or {}).values()
                    if e.name != "exception"]
        blob = " | ".join(strings)
        assert text not in blob
        assert not any(re.search(rf"(?<![\d.]){v}(?![\d.])", blob) for v in bpm_values), span.name


def test_span_dump_is_json_serializable(traced):
    run, exporter = traced
    run()
    for span in exporter.get_finished_spans():
        assert json.loads(json.dumps(span_to_dict(span)))["name"] == span.name


def test_jsonl_exporter_and_waterfall(tmp_path):
    out = tmp_path / "spans.jsonl"
    provider, tracer = make_tracer(JsonlSpanExporter(out))
    run_week_traced(ROWS, MockLLM(good), tracer, patient_id="SYN-T01", run_id="r")
    provider.shutdown()
    spans = [json.loads(x) for x in out.read_text().splitlines()]
    assert len(spans) == 5 and all(s["duration_ms"] >= 0 for s in spans)
    view = waterfall(spans).splitlines()
    assert view[0].startswith("run_week")
    assert view[-1].startswith("    llm_call")          # depth 2: child of write_summary
