"""Per-run traces (ADR 0014), the retrieval audit (review R3) and the run viewer."""

import json
import re
from datetime import UTC, datetime
from pathlib import Path

import pytest
from test_p2 import kb  # noqa: F401  (module-scoped knowledge-base fixture)

from agent.audit import AuditLog
from agent.graph import RunContext, run_week
from agent.llm import MockLLM
from agent.rules import load_rules
from agent.state import AgentState, RunConfig
from agent.tools import build_restricted_registry
from agent.tools.base import WeekCache
from agent.tools.models import ToolError
from agent.trace_view import collect, render_html, write_views
from agent.tracing import ALLOWED_PREFIXES, NullTracer, RunTracer, load_spans
from knowledge.services import unavailable
from sandbox.simulated_llm import simulated_agent_llm

S, E = datetime(2026, 3, 2, tzinfo=UTC), datetime(2026, 3, 9, tzinfo=UTC)


def traced_run(local_client, run_dir: Path, *, mode="p1", knowledge=None, llm=None, pid="SYN-0009",
               user="Dr Test"):
    audit = AuditLog(run_dir / "trace" / "audit.jsonl", run_id=f"run-{pid}")
    reg = build_restricted_registry(local_client, audit=audit)
    reg.knowledge, reg.requested_by_user = knowledge, user
    tracer = RunTracer(run_dir / "trace" / "spans.jsonl")
    ctx = RunContext(registry=reg, audit=audit, rules=load_rules(), llm=llm, run_dir=run_dir,
                     mode=mode, tracer=tracer)
    st = run_week(AgentState(config=RunConfig(run_id=f"run-{pid}", patient_id=pid,
                                              window_start=S, window_end=E,
                                              llm_enabled=llm is not None)), ctx)
    tracer.shutdown()
    events = [json.loads(x) for x in (run_dir / "trace" / "audit.jsonl").read_text().splitlines()]
    return st, load_spans(run_dir / "trace" / "spans.jsonl"), events


def test_every_node_tool_and_llm_call_is_a_nested_span(local_client, tmp_path):
    st, spans, events = traced_run(local_client, tmp_path / "r", llm=MockLLM(simulated_agent_llm))
    by_id = {s["span_id"]: s for s in spans}
    roots = [s for s in spans if s["parent_id"] is None]
    assert len(roots) == 1 and roots[0]["name"] == "run_week"
    assert len({s["trace_id"] for s in spans}) == 1                        # one run = one trace
    nodes = [s for s in spans if s["name"].startswith("node:")]
    finished = [e["node"] for e in events if e["event"] == "node_finished"]
    assert [s["name"][5:] for s in sorted(nodes, key=lambda s: s["start_ns"])] == finished
    assert all(by_id[s["parent_id"]]["name"] == "run_week" for s in nodes)
    tools = [s for s in spans if s["name"].startswith("tool:")]
    assert len(tools) == len(st.tool_calls)
    assert all(by_id[s["parent_id"]]["name"].startswith("node:") for s in tools)
    assert {s["attributes"]["tool.call_id"] for s in tools} == {t.id for t in st.tool_calls}
    llm = [s for s in spans if s["name"].startswith("llm:")]
    assert len(llm) == sum(e["event"] == "llm_call" for e in events) >= 2
    assert all("llm.latency_ms" in s["attributes"] and s["attributes"]["gen_ai.request.model"]
               for s in llm)
    assert roots[0]["attributes"]["run.status"] == "awaiting_review"


def test_spans_hold_no_patient_values(local_client, tmp_path):
    st, spans, _ = traced_run(local_client, tmp_path / "r", llm=MockLLM(simulated_agent_llm))
    hr = {str(round(o.value)) for o in local_client.observations(
        "SYN-0009", "heart_rate", S, E) if o.value >= 120}
    for s in spans:
        assert all(k.startswith(ALLOWED_PREFIXES) for k in s["attributes"]), s["name"]
        blob = json.dumps({k: v for k, v in s["attributes"].items()
                           if not k.endswith(("sha256", "_ms", "_ns", "chars", "bytes",
                                              "tokens", ".items", ".scores"))})
        assert not any(re.search(rf"(?<![\d.]){v}(?![\d.])", blob) for v in hr), s["name"]


def test_p2_retrievals_are_audited_and_traced(local_client, kb, tmp_path):  # noqa: F811
    st, spans, events = traced_run(local_client, tmp_path / "r", mode="p2", knowledge=kb)
    knowledge_calls = [t for t in st.tool_calls
                       if t.tool in ("search_guidelines", "get_patient_history")]
    retrievals = [e for e in events if e["event"] == "retrieval"]
    assert len(retrievals) == len(knowledge_calls) >= 3
    for e in retrievals:
        assert e["who"] == {"run_id": "run-SYN-0009", "agent_version": e["who"]["agent_version"],
                            "node": e["who"]["node"], "requested_by": "code",
                            "on_behalf_of": "Dr Test"}
        assert e["what"]["query"] and e["collections"] and e["status"] == "ok"
        if e["what"]["tool"] == "get_patient_history":
            assert e["collections"] == ["patient_history__SYN-0009"]
            assert e["scope"] == {"patient_id": "SYN-0009", "before_week": "2026-W10"}
    # the same ids and scores in the spans and the audit; every cited ref was retrieved
    span_ids = {i for s in spans if "retrieval.ids" in s["attributes"]
                for i in s["attributes"]["retrieval.ids"]}
    audit_ids = {r["id"] for e in retrievals for r in e["results"]}
    assert span_ids == audit_ids
    k = st.report["knowledge"]
    assert {r["ref_id"] for r in k["references"]} | {h["ref_id"] for h in k["history"]} \
        <= audit_ids
    assert not any(e["event"] == "history_retrieval" for e in events)    # R3: one format only


def test_refused_retrievals_are_audited(local_client, tmp_path):
    audit = AuditLog(tmp_path / "a.jsonl", run_id="run-x")
    reg = build_restricted_registry(local_client, audit=audit)
    reg.knowledge, reg.week = unavailable("index stale"), WeekCache("SYN-0009", S, E)
    with pytest.raises(ToolError):
        reg.call("retrieve_context", "get_patient_history", {"query": "heart rate"})
    e = [x for x in audit.events if x["event"] == "retrieval"][-1]
    assert e["status"] == "refused" and "index stale" in e["error"]
    assert e["collections"] == ["patient_history__SYN-0009"] and e["results"] == []


def test_viewer_html_and_markdown(local_client, kb, tmp_path):  # noqa: F811
    run_dir = tmp_path / "r"
    traced_run(local_client, run_dir, mode="p2", knowledge=kb, llm=MockLLM(simulated_agent_llm))
    paths = write_views(run_dir)
    page = paths["html"].read_text()
    assert page.startswith("<!DOCTYPE html>") and "<script" not in page   # no JS, no libraries
    for text in ("Timeline", "retrieve_context", "Retrievals", "kb:agent_rules/",
                 "hist:SYN-0009/2026-W08/a1", "LLM · write_narrative"):
        assert text in page, text
    md = paths["md"].read_text()
    assert "node:retrieve_context" in md and "| get_patient_history |" in md


def test_viewer_escapes_everything(tmp_path):
    trace = tmp_path / "trace"
    trace.mkdir()
    evil = "<script>alert(1)</script>"
    span = {"name": f"node:{evil}", "trace_id": "t", "span_id": "a", "parent_id": None,
            "start_ns": 0, "end_ns": 10, "duration_ms": 0.0, "status": "ERROR",
            "attributes": {"run.id": evil, "run.patient_id": "SYN-0001"}, "events": []}
    (trace / "spans.jsonl").write_text(json.dumps(span) + "\n")
    (trace / "audit.jsonl").write_text(json.dumps({
        "event": "retrieval", "who": {"node": evil}, "what": {"query": evil, "tool": "x"},
        "collections": [evil], "status": "ok", "results": [{"id": evil, "score": 1.0}]}) + "\n")
    page = render_html(collect(tmp_path))
    assert evil not in page and "&lt;script&gt;" in page and "⚠ error" in page


def test_null_tracer_is_the_default(local_client):
    ctx = RunContext(registry=build_restricted_registry(local_client), audit=AuditLog())
    assert isinstance(ctx.tracer, NullTracer) and not ctx.tracer.enabled


def test_run_cli_writes_trace_and_viewer(tmp_path, cohort_dir, capsys):
    from agent.run import main

    assert main(["--patient", "9", "--week", "2026-W10", "--llm", "off", "--local",
                 str(cohort_dir), "--out", str(tmp_path), "--requested-by", "Dr CLI"]) == 0
    summary = json.loads(capsys.readouterr().out.split("\n\nReport awaiting")[0])
    run_dir = Path(summary["files"]["trace"]).parent
    assert summary["files"]["trace_view"].endswith("trace.html")
    assert (run_dir / "trace" / "spans.jsonl").stat().st_size > 0
    assert (run_dir / "trace" / "trace.html").exists() and (run_dir / "trace" / "trace.md").exists()
    started = json.loads((run_dir / "trace" / "audit.jsonl").read_text().splitlines()[0])
    assert started["event"] == "run_started" and started["requested_by"] == "Dr CLI"
    saved = json.loads((run_dir / "run_summary.json").read_text())
    assert saved["files"]["trace_view"] == summary["files"]["trace_view"]
