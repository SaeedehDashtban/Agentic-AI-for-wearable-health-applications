"""Run the full agent graph on every patient of a cohort and collect the metrics (design §4.2).

Conditions (design §4.1):
  A  LLM off: rules + template narrative (the deterministic baseline)
  B  Gemini, pinned model (no model fallback), with investigate
  C  B without investigate (ablation of the M3 tool-use step)
  S  simulated offline LLM (sandbox/simulated_llm.py): exercises the LLM path for tests only;
     its narrative numbers say nothing about a real model.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path

from agent import config
from agent.audit import AuditLog
from agent.graph import RunContext, run_week, save_trace
from agent.report.checks import run_checks
from agent.rules import load_rules
from agent.state import AgentState, RunConfig
from agent.tools import build_restricted_registry
from agent.tools.registry import ToolRegistry
from agent_eval.errors import Failure, attribute
from agent_eval.matching import (
    Label,
    MatchResult,
    Reported,
    expected_attention,
    load_labels,
    match,
    reported_items,
)

CONDITIONS = {
    "A": {"llm": None, "investigate": False, "label": "LLM off (rules + template narrative)"},
    "B": {"llm": "gemini", "investigate": True, "label": "Gemini pinned, with investigate"},
    "C": {"llm": "gemini", "investigate": False, "label": "Gemini pinned, no investigate"},
    "S": {"llm": "simulated", "investigate": True, "label": "simulated LLM (pipeline check only)"},
}
UNSUPPORTED_CHECKS = frozenset({"numbers", "citations"})


def make_llm(kind: str | None, model: str | None = None):
    if kind is None:
        return None
    if kind == "simulated":
        from agent.llm import MockLLM
        from sandbox.simulated_llm import simulated_agent_llm

        return MockLLM(simulated_agent_llm)
    from agent.llm import get_llm

    return get_llm("gemini", model=model, fallback=False,
                   min_interval_s=config.LLM_MIN_CALL_INTERVAL_S)


@dataclass
class RunResult:
    patient_id: str
    condition: str
    status: str
    run_dir: str
    wall_s: float
    labels: list[Label]
    items: list[Reported]
    match: MatchResult
    attention: str | None
    expected_attention: str
    narrative_source: str | None
    narrative_attempts: int
    node_ms: dict[str, float]
    llm_calls: int
    tokens_in: int
    tokens_out: int
    tokens_thinking: int
    llm_latency_ms: float
    models: list[str]
    tool_calls: int
    draft_issues: list[dict]          # guardrail issues on drafts that were later fixed/replaced
    final_issues: list[dict]          # guardrail issues still present in the saved report
    narrative_claims_checked: int     # summary + finding texts + questions checked
    citations: int
    citations_resolved: int
    replayed: int
    replay_identical: int
    failures: list[Failure] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    candidates: list[dict] = field(default_factory=list)  # analyzer candidate windows


def _cited_ids(report: dict) -> list[str]:
    ids = [e["tool_call_id"] for a in report["anomalies"] for e in a["evidence"]]
    ids += [r for i in report["data_quality"] for r in i["evidence_refs"]]
    for d in report["domains"]:
        ids += [m["evidence_ref"] for m in d["metrics"]]
        ids += [r for f in d["findings"] for r in f["evidence_refs"]]
    ids += [m["evidence_ref"] for m in report["overview"]["key_metrics"]]
    return ids


def _replay(state: AgentState, cited: set[str], client) -> tuple[int, int]:
    """Re-execute each cited code-side data tool call; identical item count and size = pass.
    LLM-requested calls (investigate) are served from the in-memory week and are not replayed."""
    n = same = 0
    for rec in state.tool_calls:
        if rec.id not in cited or rec.requested_by != "code" or rec.status != "ok":
            continue
        reg = ToolRegistry(client)
        try:
            res = reg.call(rec.node, rec.tool, rec.args)
            new = reg.records[-1]
            same += (new.result_items, new.result_bytes) == (rec.result_items, rec.result_bytes)
            del res
        except Exception:  # a replay that fails is simply not identical
            pass
        n += 1
    return n, same


def _narrative_units(report: dict) -> int:
    return (1 + sum(len(d["findings"]) for d in report["domains"])
            + len(report["questions_for_clinician"]))


def run_patient(pid: str, start: datetime, client, condition: str, cohort_dir: Path,
                out_dir: Path, model: str | None = None, mode: str = "p1",
                knowledge=None, ctx_overrides: dict | None = None) -> RunResult:
    """``mode``/``knowledge``: P1 (default) or P2 with the given KnowledgeServices (ADR 0021)."""
    cond = CONDITIONS[condition]
    run_id = f"eval-{condition}-{pid}-{start:%G-W%V}"
    run_dir = out_dir / pid
    audit = AuditLog(run_dir / "trace" / "audit.jsonl", run_id=run_id)
    if audit.path and audit.path.exists():
        audit.path.unlink()  # a re-run replaces the previous trace
    llm = make_llm(cond["llm"], model)
    registry = build_restricted_registry(client, audit=audit)
    registry.knowledge = knowledge if mode == "p2" else None
    ctx = RunContext(registry=registry, audit=audit, rules=load_rules(), llm=llm,
                     run_dir=run_dir, investigate=cond["investigate"], mode=mode,
                     **(ctx_overrides or {}))
    state = AgentState(config=RunConfig(
        run_id=run_id, patient_id=pid, window_start=start, window_end=start + timedelta(days=7),
        llm_enabled=llm is not None, max_tool_calls=config.MAX_TOOL_CALLS,
        max_narrative_attempts=config.MAX_NARRATIVE_ATTEMPTS))
    t0 = time.perf_counter()
    state = run_week(state, ctx)
    wall = time.perf_counter() - t0
    save_trace(state, ctx)

    labels = load_labels(cohort_dir, pid)
    report = state.report
    items = reported_items(report) if report else []
    m = match(labels, items)
    exp_att = expected_attention(labels)
    node_ms: dict[str, float] = {}
    for e in audit.events:
        if e["event"] == "node_finished":
            node_ms[e["node"]] = node_ms.get(e["node"], 0.0) + e["duration_ms"]
    guard = [e for e in audit.events if e["event"] == "guardrail"]
    draft_issues = [i for e in guard if not e["passed"] for i in e["issues"]
                    if e.get("narrative_source") == "llm"]
    final_issues, cited = [], []
    if report:
        final_issues = [{"check": i.check, "kind": i.kind, "location": i.location,
                         "message": i.message}
                        for i in run_checks(report, state.attention_level, state.notable_events,
                                           knowledge=state.knowledge)]
        cited = _cited_ids(report)
    ok_ids = {r.id for r in state.tool_calls if r.status in ("ok", "no_data")}
    replayed, identical = _replay(state, set(cited), client)
    calls = list(llm.calls) if llm is not None else []
    res = RunResult(
        patient_id=pid, condition=condition, status=state.status.value, run_dir=str(run_dir),
        wall_s=wall, labels=labels, items=items, match=m, attention=state.attention_level,
        expected_attention=exp_att, narrative_source=state.narrative_source,
        narrative_attempts=state.narrative_attempts, node_ms=node_ms, llm_calls=len(calls),
        tokens_in=sum(c.prompt_tokens or 0 for c in calls),
        tokens_out=sum(c.output_tokens or 0 for c in calls),
        tokens_thinking=sum(c.thinking_tokens or 0 for c in calls),
        llm_latency_ms=sum(c.latency_ms or 0 for c in calls),
        models=sorted({c.model for c in calls if c.model}), tool_calls=len(state.tool_calls),
        draft_issues=draft_issues, final_issues=final_issues,
        narrative_claims_checked=_narrative_units(report) if report else 0,
        citations=len(cited), citations_resolved=sum(c in ok_ids for c in cited),
        replayed=replayed, replay_identical=identical, errors=list(state.errors),
        candidates=[{k: e.get(k) for k in ("kind", "start_utc", "end_utc", "duration_min",
                                            "hr_mean")} | {"domain": d}
                    for d, dr in state.domain_results.items() for e in dr.events
                    if e.get("kind") not in ("night", "activity_bout")])
    res.failures = attribute(pid, labels, m, state, items, exp_att, str(run_dir),
                             final_issues, draft_issues, llm is not None)
    return res
