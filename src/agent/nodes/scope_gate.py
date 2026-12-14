"""Node 0, scope_gate (design §2.5 #0, FR-1). Deterministic. Rejects the request BEFORE any data
access: one synthetic patient id, a window of exactly 7 days, in UTC."""

from __future__ import annotations

import re
from datetime import UTC, timedelta

from agent.graph import RunContext
from agent.state import AgentState, RunStatus

PATIENT_ID = re.compile(r"^SYN-\d{4}$")


def check_scope(patient_id: str, start, end) -> list[str]:
    problems = []
    if not PATIENT_ID.match(patient_id):
        problems.append(f"patient id {patient_id!r} is not one synthetic id (SYN-####)")
    if start.utcoffset() != timedelta(0) or end.utcoffset() != timedelta(0):
        problems.append("window must be in UTC")
    if end - start != timedelta(days=7):
        problems.append(f"window must be exactly 7 days (got {end - start})")
    if start.astimezone(UTC).time().isoformat() != "00:00:00":
        problems.append("window must start at 00:00 UTC")
    return problems


def scope_gate(state: AgentState, ctx: RunContext) -> dict:
    cfg = state.config
    problems = check_scope(cfg.patient_id, cfg.window_start, cfg.window_end)
    if problems:
        return {"status": RunStatus.FAILED,
                "errors": [*state.errors, *(f"scope_gate: {p}" for p in problems)]}
    return {}
