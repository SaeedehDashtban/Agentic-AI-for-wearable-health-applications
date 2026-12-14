"""Plain-Python graph runner (ADR 0007). Implemented so far: the first nodes of design §2.2.

A node is a function ``(state, ctx) -> dict`` returning the state fields it updates. The runner:
- checks the node's inputs are present before running it;
- checks the node only wrote fields it declared (design §2.4: "each node writes only its listed
  output fields; tests enforce this");
- writes node start/end/duration to the audit log;
- stops when a node sets ``status = failed``.
"""

from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import dataclass, field

from agent.audit import AuditLog
from agent.rules import Rules, load_rules
from agent.state import AgentState, RunStatus
from agent.tools.registry import ToolRegistry

UNIVERSAL_WRITES = frozenset({"errors"})  # any node may record an error


class NodeContractError(RuntimeError):
    """A node read a missing input or wrote a field it did not declare (a bug)."""


@dataclass
class RunContext:
    registry: ToolRegistry | None
    audit: AuditLog
    rules: Rules = field(default_factory=load_rules)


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
    from agent.nodes.assess_data_quality import assess_data_quality
    from agent.nodes.load_patient_week import load_patient_week

    return [
        NodeSpec("load_patient_week", load_patient_week, reads=frozenset({"config"}),
                 writes=frozenset({"week", "tool_calls", "status"}), needs_tools=True),
        NodeSpec("assess_data_quality", assess_data_quality, reads=frozenset({"week"}),
                 writes=frozenset({"data_quality"}), aliases=("validate_and_clean",)),
        NodeSpec("analyze_cardio", analyze_cardio, reads=frozenset({"week", "data_quality"}),
                 writes=frozenset({"domain_results"}), aliases=("vitals",)),
    ]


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


def run_until(target: str, state: AgentState, ctx: RunContext) -> AgentState:
    """Run nodes in graph order up to and including ``target`` (or until a node fails)."""
    target_spec = resolve(target)
    for spec in _nodes():
        state = run_node(spec, state, ctx)
        if state.status == RunStatus.FAILED or spec.name == target_spec.name:
            break
    return state
