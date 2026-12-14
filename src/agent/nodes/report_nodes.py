"""Nodes 6, 8, 8b, 9: assemble_report, guardrail_check, fallback_narrative, human_review
(design §2.5). All deterministic."""

from __future__ import annotations

import json

from agent.graph import RunContext, save_trace
from agent.report.assemble import build_report
from agent.report.checks import run_checks
from agent.report.narrative import apply_narrative
from agent.report.narrative import fallback_narrative as template_narrative
from agent.report.render import render_markdown
from agent.state import AgentState, GuardrailResult, RunStatus


def assemble_report(state: AgentState, ctx: RunContext) -> dict:
    audit_ref = "trace/audit.jsonl" if ctx.run_dir else ""
    rules = ctx.rules.data_quality if ctx.rules else None
    return {"report": build_report(state, ctx.max_questions, audit_ref,
                                   good_day_coverage_pct=rules.good_day_coverage_pct
                                   if rules else None)}


def fallback_narrative(state: AgentState, ctx: RunContext) -> dict:
    """Template narrative from report facts only (no LLM). Passes the guardrail by construction."""
    report = apply_narrative(state.report, template_narrative(state.report, ctx.max_questions))
    if state.knowledge is not None:  # P2: template (extractive, cited) background texts
        from agent.report.knowledge import section_from_state

        report["knowledge"] = section_from_state(state.knowledge, state.relations)
    report["provenance"]["llm_models"] = sorted(set(state.llm_models_used))
    return {"report": report, "narrative_source": "fallback"}


def guardrail_check(state: AgentState, ctx: RunContext) -> dict:
    issues = run_checks(state.report, state.attention_level, state.notable_events,
                        knowledge=state.knowledge)
    ctx.audit.write("guardrail", passed=not issues, issues=[
        {"check": i.check, "kind": i.kind, "location": i.location, "message": i.message}
        for i in issues[:20]], narrative_source=state.narrative_source,
        attempt=state.narrative_attempts)
    return {"guardrail": GuardrailResult(passed=not issues, issues=issues)}


def human_review(state: AgentState, ctx: RunContext) -> dict:
    """The interrupt: save report + trace, end the run as awaiting_review (ADR 0009)."""
    if ctx.run_dir is not None:
        ctx.run_dir.mkdir(parents=True, exist_ok=True)
        (ctx.run_dir / "report.json").write_text(json.dumps(state.report, indent=2) + "\n")
        (ctx.run_dir / "report.md").write_text(render_markdown(state.report))
        save_trace(state.model_copy(update={"status": RunStatus.AWAITING_REVIEW}), ctx)
    ctx.audit.write("awaiting_review", run_dir=str(ctx.run_dir) if ctx.run_dir else None)
    return {"status": RunStatus.AWAITING_REVIEW}
