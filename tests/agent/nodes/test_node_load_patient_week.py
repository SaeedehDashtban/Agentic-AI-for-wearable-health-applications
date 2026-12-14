"""Node load_patient_week (design §2.5 #1)."""

from datetime import UTC, datetime

import pytest

from agent.audit import AuditLog
from agent.graph import RunContext, resolve, run_node
from agent.state import AgentState, RunConfig, RunStatus
from agent.tools import build_restricted_registry
from agent.tools.technohealth import TechnohealthError

S, E = datetime(2026, 3, 2, tzinfo=UTC), datetime(2026, 3, 9, tzinfo=UTC)


def run_load(client, pid):
    ctx = RunContext(registry=build_restricted_registry(client), audit=AuditLog())
    st = AgentState(config=RunConfig(run_id="t", patient_id=pid, window_start=S, window_end=E))
    return run_node(resolve("load_patient_week"), st, ctx), ctx


def test_fixed_call_list_with_medications(local_client):
    st, ctx = run_load(local_client, "SYN-0009")
    assert [r.tool for r in st.tool_calls] == [
        "get_patient_profile", "get_daily_summary", "get_coverage", "get_sleep_sessions",
        "get_medications", "get_observations", "get_observations", "get_observations",
        "get_observations"]
    w = st.week
    assert len(w.sleep) == 7 and len(w.doses) == 14 and len(w.daily) == 7
    assert set(w.observations) == {"heart_rate", "steps", "eda", "skin_temp"}
    assert w.source_calls["heart_rate"] == "tc-06" and st.errors == []
    assert ctx.registry.week is not None  # investigation tools can use the loaded week


def test_no_medication_call_without_schedule(local_client):
    st, _ = run_load(local_client, "SYN-0001")
    assert len(st.tool_calls) == 8 and "get_medications" not in [r.tool for r in st.tool_calls]
    assert st.week.doses == [] and "medications" not in st.week.source_calls


def test_profile_never_contains_generator_parameters(local_client):
    st, _ = run_load(local_client, "SYN-0001")
    assert "baseline_rhr_bpm" not in st.week.patient.model_dump()


def test_unknown_patient_fails_the_run(local_client):
    st, _ = run_load(local_client, "SYN-9999")
    assert st.status == RunStatus.FAILED and st.week is None
    assert "profile unavailable" in st.errors[0]


class FlakyClient:
    """Wraps a real client; one stream always fails (e.g. EDA after all retries)."""

    def __init__(self, inner, fail_modality):
        self.inner, self.fail_modality = inner, fail_modality

    def __getattr__(self, name):
        return getattr(self.inner, name)

    def observations(self, pid, modality, s, e):
        if modality == self.fail_modality:
            raise TechnohealthError("503 after retries", 503, retryable=True)
        return self.inner.observations(pid, modality, s, e)


def test_one_failed_stream_is_recorded_and_run_continues(local_client):
    st, _ = run_load(FlakyClient(local_client, "eda"), "SYN-0001")
    assert st.status == RunStatus.RUNNING
    assert st.week.observations["eda"] == [] and "eda" not in st.week.source_calls
    assert any("eda not loaded (UNAVAILABLE)" in e for e in st.errors)


def test_node_writes_only_declared_fields(local_client):
    before = AgentState(config=RunConfig(run_id="t", patient_id="SYN-0001", window_start=S,
                                         window_end=E))
    after, _ = run_load(local_client, "SYN-0001")
    changed = {f for f in AgentState.model_fields if getattr(before, f) != getattr(after, f)}
    assert changed <= {"week", "tool_calls", "status", "errors"}


@pytest.mark.parametrize("pid", [f"SYN-{i:04d}" for i in range(1, 11)])
def test_api_calls_per_run_within_budget(local_client, pid):
    st, _ = run_load(local_client, pid)
    assert len(st.tool_calls) <= 10
