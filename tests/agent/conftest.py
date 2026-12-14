"""Helpers shared by the full-graph tests (all offline: local cohort + mock/scripted LLM)."""

from datetime import UTC, datetime

import pytest

from agent.audit import AuditLog
from agent.graph import RunContext
from agent.rules import load_rules
from agent.state import AgentState, RunConfig
from agent.tools import build_restricted_registry

S, E = datetime(2026, 3, 2, tzinfo=UTC), datetime(2026, 3, 9, tzinfo=UTC)
PATIENTS = [f"SYN-{i:04d}" for i in range(1, 11)]


def new_state(pid="SYN-0009", start=S, end=E, llm=False) -> AgentState:
    return AgentState(config=RunConfig(run_id="t", patient_id=pid, window_start=start,
                                       window_end=end, llm_enabled=llm))


@pytest.fixture
def make_ctx(local_client):
    """make_ctx(llm=None, client=None, run_dir=None, investigate=True) -> RunContext."""

    def _make(llm=None, client=None, run_dir=None, investigate=True):
        audit = AuditLog(run_dir / "trace" / "audit.jsonl" if run_dir else None, run_id="t")
        return RunContext(registry=build_restricted_registry(client or local_client, audit=audit),
                          audit=audit, rules=load_rules(), llm=llm, run_dir=run_dir,
                          investigate=investigate)

    return _make
