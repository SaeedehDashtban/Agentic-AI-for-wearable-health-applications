"""Agent graph v1: plain-Python runner with the designed routing (ADR 0007, design §2.2, §2.9).

A node is a function ``(state, ctx) -> dict`` returning the state fields it updates. The runner:
- checks the node's inputs are present before running it;
- checks the node only wrote fields it declared (design §2.4);
- writes node start/end/duration and every routing decision to the audit log;
- routes as in design §2.9, including the M2 retry limit and the human-review interrupt.

Human review is an interrupt implemented as "save checkpoint and stop": ``run_week`` ends with
status ``awaiting_review``; ``agent.review`` resumes it later at ``finalize``.

Graceful degradation (FR-14):
- Technohealth API down -> load_patient_week fails the run cleanly (trace still saved);
- LLM down -> after the first LLM failure the context marks the LLM unavailable for the rest of
  the run (circuit breaker), investigate is skipped and the narrative falls back to templates.
"""

from __future__ import annotations

import hashlib
import json
import time
import traceback
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from agent import config
from agent.audit import AuditLog
from agent.prompts import library as prompts
from agent.rules import Rules, load_rules
from agent.state import CORE_DOMAINS, AgentState, RunStatus
from agent.tools.registry import ToolRegistry

UNIVERSAL_WRITES = frozenset({"errors"})  # any node may record an error


class NodeContractError(RuntimeError):
    """A node read a missing input or wrote a field it did not declare (a bug)."""


class LLMUnavailable(RuntimeError):
    """The LLM failed (after the wrapper's retries/fallbacks) or is switched off for this run."""


@dataclass
class RunContext:
    registry: ToolRegistry | None
    audit: AuditLog
    rules: Rules = field(default_factory=load_rules)
    llm: Any = None  # LLMClient; None = deterministic run (no LLM)
    run_dir: Path | None = None  # where human_review saves report + trace
    investigate: bool = True  # False = ablation C (design §4.1)
    max_questions: int = config.MAX_QUESTIONS
    llm_down: bool = False
    llm_trace: list[dict] = field(default_factory=list)
    mode: str = config.MODE  # "p1" | "p2" (ADR 0021); p2 needs registry.knowledge
    tracer: Any = field(default_factory=lambda: __import__("agent.tracing").tracing.NullTracer())
    retrieval_k: int = 2  # P2: passages per search (evaluation ablation: 3 / 5 / 10)
    use_history: bool = True  # P2: retrieve the patient's earlier weeks (ablation: off)

    @property
    def llm_available(self) -> bool:
        return self.llm is not None and not self.llm_down

    def ask(self, node: str, prompt: prompts.RenderedPrompt) -> str:
        """The only way nodes call the LLM: audited, traced, with a circuit breaker."""
        if not self.llm_available:
            raise LLMUnavailable("LLM disabled or unavailable for this run")
        system = prompts.render("agent.system")
        n_before = len(self.llm.calls)
        started = time.perf_counter()
        with self.tracer.span(f"llm:{node}", **{"llm.node": node,
                                                 "llm.prompt_id": prompt.prompt_id}) as span:
            try:
                reply = self.llm.complete(prompt.text, system=system.text)
            except Exception as exc:
                self.llm_down = True
                self.audit.write("llm_error", node=node, prompt_id=prompt.prompt_id,
                                 error=f"{type(exc).__name__}: {str(exc)[:200]}")
                span.error(f"{type(exc).__name__}")
                raise LLMUnavailable(f"{type(exc).__name__}: {exc}") from exc
            call = self.llm.calls[-1] if len(self.llm.calls) > n_before else None
            span.set(**{"gen_ai.request.model": getattr(call, "model", None),
                        "gen_ai.usage.input_tokens": getattr(call, "prompt_tokens", None),
                        "gen_ai.usage.output_tokens": getattr(call, "output_tokens", None),
                        "llm.thinking_tokens": getattr(call, "thinking_tokens", None),
                        "llm.latency_ms": round((time.perf_counter() - started) * 1000, 2),
                        "llm.prompt_sha256": hashlib.sha256(prompt.text.encode()).hexdigest(),
                        "llm.prompt_chars": len(prompt.text), "llm.reply_chars": len(reply)})
        call = self.llm.calls[-1] if len(self.llm.calls) > n_before else None
        record = {
            "node": node, "prompt_id": prompt.prompt_id,
            "template_sha256": prompt.template_sha256,
            "prompt_sha256": hashlib.sha256(prompt.text.encode()).hexdigest(),
            "model": getattr(call, "model", None),
            "prompt_tokens": getattr(call, "prompt_tokens", None),
            "output_tokens": getattr(call, "output_tokens", None),
            "thinking_tokens": getattr(call, "thinking_tokens", None),
            "latency_ms": round((time.perf_counter() - started) * 1000, 2),
            "prompt_chars": len(prompt.text), "reply_chars": len(reply),
        }
        self.audit.write("llm_call", **record)
        # Full prompt/response go to the trace file (facts only, never raw sensor rows).
        self.llm_trace.append({**record, "system": system.text, "prompt": prompt.text,
                               "reply": reply})
        return reply


@dataclass(frozen=True)
class NodeSpec:
    name: str
    func: Callable[[AgentState, RunContext], dict]
    reads: frozenset[str]
    writes: frozenset[str]
    aliases: tuple[str, ...] = ()
    needs_tools: bool = False


def _nodes() -> list[NodeSpec]:
    from agent.nodes.analyze_cardio import analyze_cardio
    from agent.nodes.analyzers import (
        analyze_activity,
        analyze_medication,
        analyze_physiology,
        analyze_sleep,
    )
    from agent.nodes.assess_data_quality import assess_data_quality
    from agent.nodes.detect_anomalies import detect_anomalies
    from agent.nodes.investigate import investigate
    from agent.nodes.load_patient_week import load_patient_week
    from agent.nodes.p2_nodes import relate_findings, retrieve_context
    from agent.nodes.report_nodes import (
        assemble_report,
        fallback_narrative,
        guardrail_check,
        human_review,
    )
    from agent.nodes.scope_gate import scope_gate
    from agent.nodes.write_narrative import write_narrative

    analyzer_reads = frozenset({"week", "data_quality"})
    domain = frozenset({"domain_results"})
    return [
        NodeSpec("scope_gate", scope_gate, frozenset({"config"}), frozenset({"status"})),
        NodeSpec("load_patient_week", load_patient_week, frozenset({"config"}),
                 frozenset({"week", "tool_calls", "status"}), needs_tools=True),
        NodeSpec("assess_data_quality", assess_data_quality, frozenset({"week"}),
                 frozenset({"data_quality"}), aliases=("validate_and_clean",)),
        NodeSpec("analyze_cardio", analyze_cardio, analyzer_reads, domain, aliases=("vitals",)),
        NodeSpec("analyze_activity", analyze_activity, analyzer_reads, domain),
        NodeSpec("analyze_sleep", analyze_sleep, analyzer_reads, domain),
        NodeSpec("analyze_physiology", analyze_physiology, analyzer_reads, domain),
        NodeSpec("analyze_medication", analyze_medication, analyzer_reads, domain),
        NodeSpec("detect_anomalies", detect_anomalies, frozenset({"data_quality"}),
                 frozenset({"anomalies", "notable_events", "attention_level"})),
        NodeSpec("investigate", investigate, frozenset({"data_quality"}),
                 frozenset({"observations", "candidate_questions", "tool_calls",
                            "llm_models_used"}), needs_tools=True),
        NodeSpec("relate_findings", relate_findings, frozenset({"data_quality"}),
                 frozenset({"relations", "knowledge", "tool_calls"}), needs_tools=True),
        NodeSpec("retrieve_context", retrieve_context, frozenset({"data_quality"}),
                 frozenset({"knowledge", "tool_calls"}), needs_tools=True),
        NodeSpec("assemble_report", assemble_report, frozenset({"week", "data_quality"}),
                 frozenset({"report"})),
        NodeSpec("write_narrative", write_narrative, frozenset({"report"}),
                 frozenset({"report", "narrative_attempts", "narrative_source",
                            "llm_models_used"})),
        NodeSpec("fallback_narrative", fallback_narrative, frozenset({"report"}),
                 frozenset({"report", "narrative_source"})),
        NodeSpec("guardrail_check", guardrail_check, frozenset({"report"}),
                 frozenset({"guardrail"})),
        NodeSpec("human_review", human_review, frozenset({"report", "guardrail"}),
                 frozenset({"status"})),
    ]


ANALYZERS = ("analyze_cardio", "analyze_activity", "analyze_sleep", "analyze_physiology",
             "analyze_medication")


def node_specs() -> list[NodeSpec]:
    return _nodes()


def resolve(name: str) -> NodeSpec:
    for spec in _nodes():
        if name == spec.name or name in spec.aliases:
            return spec
    known = [n for s in _nodes() for n in (s.name, *s.aliases)]
    raise KeyError(f"unknown node {name!r}; known: {known}")


def run_node(spec: NodeSpec, state: AgentState, ctx: RunContext) -> AgentState:
    missing = [f for f in spec.reads if getattr(state, f) is None]
    if missing:
        raise NodeContractError(f"{spec.name}: missing inputs {missing} (run the earlier nodes)")
    if spec.needs_tools and ctx.registry is None:
        raise NodeContractError(f"{spec.name}: needs a tool registry")
    ctx.audit.write("node_started", node=spec.name)
    started = time.perf_counter()
    updates = spec.func(state, ctx)
    undeclared = set(updates) - spec.writes - UNIVERSAL_WRITES
    if undeclared:
        raise NodeContractError(f"{spec.name}: wrote undeclared fields {sorted(undeclared)}")
    new_state = state.model_copy(update=updates)
    ctx.audit.write(
        "node_finished",
        node=spec.name,
        duration_ms=round((time.perf_counter() - started) * 1000, 2),
        wrote=sorted(updates),
        status=new_state.status.value,
        new_errors=len(new_state.errors) - len(state.errors),
    )
    return new_state


class _Stop(Exception):
    def __init__(self, state: AgentState):
        self.state = state


def run_week(state: AgentState, ctx: RunContext, until: str | None = None) -> AgentState:
    """Run the graph with the routing of design §2.9. ``until``: stop after that node.
    One trace span for the run (ADR 0014); nodes, tools and LLM calls nest under it."""
    if ctx.registry is not None:
        ctx.registry.tracer = ctx.tracer
    cfg = state.config
    with ctx.tracer.span("run_week", **{
            "run.id": cfg.run_id, "run.patient_id": cfg.patient_id, "run.mode": ctx.mode,
            "run.week": f"{cfg.window_start:%G-W%V}", "run.llm": ctx.llm is not None}) as span:
        final = _run_week(state, ctx, until)
        span.set(**{"run.status": final.status.value,
                    "run.narrative_source": final.narrative_source,
                    "run.anomalies": len(final.anomalies)})
        if final.status == RunStatus.FAILED:
            span.error("; ".join(final.errors)[:200])
        return final


def _run_week(state: AgentState, ctx: RunContext, until: str | None = None) -> AgentState:
    target = resolve(until).name if until else None

    def step(name: str, st: AgentState) -> AgentState:
        try:
            with ctx.tracer.span(f"node:{name}", **{"node.name": name}) as span:
                try:
                    st = run_node(resolve(name), st, ctx)
                except Exception as exc:
                    span.error(type(exc).__name__)
                    raise
                span.set(**{"node.status": st.status.value})
        except NodeContractError:
            raise  # a wiring bug: surface it in tests
        except Exception as exc:  # review C3: a crash ends the run cleanly, with a trace
            ctx.audit.write("node_crashed", node=name, error=f"{type(exc).__name__}: {exc}"[:300],
                            traceback=traceback.format_exc()[-3000:])
            raise _Stop(st.model_copy(update={
                "status": RunStatus.FAILED,
                "errors": [*st.errors, f"{name}: crashed ({type(exc).__name__}: {exc})"]})) \
                from exc
        if st.status == RunStatus.FAILED or name == target:
            raise _Stop(st)
        return st

    def route(decision: str, **why) -> None:
        ctx.audit.write("route", decision=decision, **why)

    def fail(st: AgentState, reason: str) -> AgentState:
        route("failed", reason=reason)
        return st.model_copy(update={"status": RunStatus.FAILED,
                                     "errors": [*st.errors, reason]})

    try:
        state = step("scope_gate", state)
        state = step("load_patient_week", state)
        state = step("assess_data_quality", state)

        usable_core = state.data_quality.usable_domains & CORE_DOMAINS
        if usable_core:
            for name in ANALYZERS:
                state = step(name, state)
            state = step("detect_anomalies", state)
        else:
            route("insufficient_data", reason="no core domain usable; analyzers skipped")

        if (usable_core and ctx.investigate and ctx.llm_available
                and (state.anomalies or state.notable_events)):
            route("investigate", anomalies=len(state.anomalies),
                  notable=len(state.notable_events))
            state = step("investigate", state)
        else:
            route("skip_investigate", llm=ctx.llm_available, enabled=ctx.investigate)

        if ctx.mode == "p2":  # ADR 0021: cross-domain relations + cited background (code only)
            route("p2_retrieval", knowledge=bool(getattr(ctx.registry, "knowledge", None)))
            state = step("relate_findings", state)
            state = step("retrieve_context", state)

        state = step("assemble_report", state)
        max_attempts = state.config.max_narrative_attempts
        state = step("write_narrative" if ctx.llm_available else "fallback_narrative", state)
        while True:
            if state.narrative_source != "fallback" and (
                    ctx.llm_down or state.narrative_source is None):
                # the LLM went down, or produced no usable narrative
                if ctx.llm_available and state.narrative_attempts < max_attempts:
                    route("retry_write_narrative", reason="no usable narrative",
                          attempts=state.narrative_attempts)
                    state = step("write_narrative", state)
                    continue
                route("fallback_narrative", reason="LLM unavailable or attempts exhausted")
                state = step("fallback_narrative", state)
            state = step("guardrail_check", state)
            g = state.guardrail
            if g.passed:
                route("human_review", narrative_source=state.narrative_source,
                      attempts=state.narrative_attempts)
                break
            structural = [i for i in g.issues if i.kind == "structural"]
            if structural:
                return fail(state, "guardrail_check: structural issue (bug): "
                            + "; ".join(f"{i.check}: {i.message}" for i in structural[:3]))
            if state.narrative_source == "fallback":
                return fail(state, "guardrail_check: template narrative failed its own checks "
                            "(bug): " + "; ".join(i.message for i in g.issues[:3]))
            if ctx.llm_available and state.narrative_attempts < max_attempts:
                route("retry_write_narrative", reason="guardrail feedback",
                      issues=len(g.issues), attempts=state.narrative_attempts)
                state = step("write_narrative", state)
            else:
                route("fallback_narrative", reason="narrative retry limit reached",
                      attempts=state.narrative_attempts)
                state = step("fallback_narrative", state)
        state = step("human_review", state)
    except _Stop as stop:
        return stop.state
    return state


def run_until(target: str, state: AgentState, ctx: RunContext) -> AgentState:
    """Run the graph (with routing) up to and including ``target``."""
    return run_week(state, ctx, until=target)


def save_trace(state: AgentState, ctx: RunContext) -> None:
    """Write the trace files (checkpoint without raw rows + full LLM trace) to run_dir/trace."""
    if ctx.run_dir is None:
        return
    trace = ctx.run_dir / "trace"
    trace.mkdir(parents=True, exist_ok=True)
    (trace / "state.json").write_text(state.to_checkpoint())
    with (trace / "llm_calls.jsonl").open("w") as f:
        for rec in ctx.llm_trace:
            f.write(json.dumps(rec) + "\n")
