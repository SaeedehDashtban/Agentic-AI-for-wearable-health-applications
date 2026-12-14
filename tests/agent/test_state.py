"""AgentState schema (design §2.4)."""

from datetime import UTC, datetime

import pytest
from pydantic import ValidationError

from agent.state import AgentState, Anomaly, Evidence, ReviewDecision, RunConfig, RunStatus
from agent.tools.models import PatientProfile

S, E = datetime(2026, 3, 2, tzinfo=UTC), datetime(2026, 3, 9, tzinfo=UTC)


def config(**kw):
    return RunConfig(run_id="r1", patient_id="SYN-0009", window_start=S, window_end=E, **kw)


def test_defaults_match_design():
    st = AgentState(config=config())
    assert st.status == RunStatus.RUNNING and st.week is None and st.anomalies == []
    assert st.config.max_tool_calls == 4 and st.config.max_narrative_attempts == 3


def test_config_is_frozen_and_rejects_unknown_fields():
    cfg = config()
    with pytest.raises(ValidationError):
        cfg.patient_id = "SYN-0001"
    with pytest.raises(ValidationError):
        RunConfig(run_id="r", patient_id="SYN-0001", window_start=S, window_end=E, x=1)


def test_naive_or_backwards_windows_rejected():
    with pytest.raises(ValidationError):
        RunConfig(run_id="r", patient_id="SYN-0001", window_start=datetime(2026, 3, 2),
                  window_end=E)
    with pytest.raises(ValidationError):
        AgentState(config=RunConfig(run_id="r", patient_id="SYN-0001", window_start=E,
                                    window_end=S))


def test_anomaly_requires_evidence():
    with pytest.raises(ValidationError):
        Anomaly(anomaly_id="A1", type="HIGH_HR_AT_REST", severity="urgent-review",
                start_utc=S, end_utc=E, description="x", rule_id="R", confidence="high",
                evidence=[])
    Anomaly(anomaly_id="A1", type="HIGH_HR_AT_REST", severity="urgent-review", start_utc=S,
            end_utc=E, description="x", rule_id="R", confidence="high",
            evidence=[Evidence(tool_call_id="tc-05", statement="40 samples")])


def test_review_needs_a_named_reviewer():
    with pytest.raises(ValidationError):
        ReviewDecision(reviewed_by="", reviewed_at_utc=S, decision="accepted")


def test_patient_profile_cannot_carry_generator_parameters():
    with pytest.raises(ValidationError):
        PatientProfile(patient_id="SYN-0001", age_band="30-39", sex="F", has_medications=False,
                       baseline_rhr_bpm=60)


def test_checkpoint_excludes_raw_week_and_round_trips(local_client):
    from agent.audit import AuditLog
    from agent.graph import RunContext, run_until
    from agent.tools import build_restricted_registry

    ctx = RunContext(registry=build_restricted_registry(local_client), audit=AuditLog())
    st = run_until("analyze_cardio", AgentState(config=config()), ctx)
    payload = st.to_checkpoint()
    assert '"week"' not in payload and "timestamp_utc" not in payload
    assert len(payload.encode()) < 200_000
    back = AgentState.from_checkpoint(payload)
    assert back.week is None and back.data_quality == st.data_quality
    assert back.domain_results == st.domain_results and back.tool_calls == st.tool_calls
