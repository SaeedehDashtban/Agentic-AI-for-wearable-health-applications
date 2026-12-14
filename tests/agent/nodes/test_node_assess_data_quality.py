"""Node assess_data_quality (design §2.5 #2, rules R-DQ-GAP-01 / R-DQ-ART-01)."""

from datetime import UTC, datetime

import pytest

from agent.audit import AuditLog
from agent.graph import RunContext, resolve, run_node, run_until
from agent.nodes._timeseries import fmt_window, missing_runs, runs
from agent.state import AgentState, RunConfig
from agent.tools import build_restricted_registry

S, E = datetime(2026, 3, 2, tzinfo=UTC), datetime(2026, 3, 9, tzinfo=UTC)


def dq_for(client, pid):
    ctx = RunContext(registry=build_restricted_registry(client), audit=AuditLog())
    st = AgentState(config=RunConfig(run_id="t", patient_id=pid, window_start=S, window_end=E))
    return run_until("assess_data_quality", st, ctx)


def at(day, hour):
    return datetime(2026, 3, day, hour, tzinfo=UTC)


def test_normal_week_has_no_issues_and_ignores_charging_gaps(local_client):
    dq = dq_for(local_client, "SYN-0001").data_quality
    assert dq.issues == []
    assert dq.usable_domains == {"heart_rate", "activity", "sleep", "stress_eda", "skin_temp"}
    assert dq.unusable_reasons == {"medication": "not_available: no medication schedule"}
    assert all(v > 90 for day in dq.coverage.values() for v in day.values())


def test_device_gaps_found_with_exact_windows(local_client):
    issues = dq_for(local_client, "SYN-0005").data_quality.issues
    assert [(i.type, i.device, i.start_utc, i.end_utc) for i in issues] == [
        ("DATA_GAP", "fitbit", at(3, 8), at(3, 20)),
        ("DATA_GAP", "empatica", at(5, 0), at(6, 0)),
    ]
    assert issues[0].modalities == ["heart_rate", "steps"] and issues[0].coverage_pct == 47.2
    assert "08:00–20:00" in issues[0].impact and "undercount" in issues[0].impact
    assert issues[1].impact.startswith("No EDA and skin temperature data all of Thu 5 Mar")
    assert [i.issue_id for i in issues] == ["DQ1", "DQ2"]


def test_night_gap_impact_mentions_resting_hr(local_client):
    (issue,) = dq_for(local_client, "SYN-0009").data_quality.issues
    assert (issue.start_utc, issue.end_utc) == (at(6, 0), at(6, 10))
    assert "resting heart rate for Fri 6 Mar cannot be computed" in issue.impact
    assert set(issue.evidence_refs) == {"tc-03", "tc-06", "tc-07"}


def test_artifacts_reported_as_data_quality_issues(local_client):
    issues = dq_for(local_client, "SYN-0008").data_quality.issues
    assert [(i.type, i.modalities, i.start_utc, i.end_utc) for i in issues] == [
        ("DATA_QUALITY_ISSUE", ["heart_rate"], at(2, 10), at(2, 11)),
        ("DATA_QUALITY_ISSUE", ["eda"], datetime(2026, 3, 5, 11, tzinfo=UTC),
         datetime(2026, 3, 5, 11, 30, tzinfo=UTC)),
    ]
    assert "EDA readings" in issues[1].impact


def test_data_is_never_modified(local_client):
    ctx = RunContext(registry=build_restricted_registry(local_client), audit=AuditLog())
    st = run_until("load_patient_week", AgentState(config=RunConfig(
        run_id="t", patient_id="SYN-0008", window_start=S, window_end=E)), ctx)
    before = st.week.model_dump_json()
    after = run_node(resolve("assess_data_quality"), st, ctx)
    assert after.week.model_dump_json() == before and after.week is st.week


def test_missing_core_streams_make_domains_unusable(local_client):
    ctx = RunContext(registry=build_restricted_registry(local_client), audit=AuditLog())
    st = run_until("load_patient_week", AgentState(config=RunConfig(
        run_id="t", patient_id="SYN-0001", window_start=S, window_end=E)), ctx)
    week = st.week.model_copy(update={
        "observations": {**st.week.observations, "heart_rate": [], "steps": []},
        "sleep": []})
    dq = run_node(resolve("assess_data_quality"), st.model_copy(update={"week": week}),
                  ctx).data_quality
    assert not dq.usable_domains & {"heart_rate", "activity", "sleep"}
    assert "only 0 of 7 days" in dq.unusable_reasons["heart_rate"]
    assert any(i.type == "DATA_GAP" and i.start_utc == S and i.end_utc == E for i in dq.issues)


def test_failed_stream_is_reported(local_client):
    ctx = RunContext(registry=build_restricted_registry(local_client), audit=AuditLog())
    st = run_until("load_patient_week", AgentState(config=RunConfig(
        run_id="t", patient_id="SYN-0001", window_start=S, window_end=E)), ctx)
    calls = {k: v for k, v in st.week.source_calls.items() if k != "eda"}
    week = st.week.model_copy(update={"source_calls": calls,
                                      "observations": {**st.week.observations, "eda": []}})
    dq = run_node(resolve("assess_data_quality"), st.model_copy(update={"week": week}),
                  ctx).data_quality
    assert "stress_eda" not in dq.usable_domains
    assert any("could not be loaded" in i.impact and i.modalities == ["eda"] for i in dq.issues)


# ---- helpers ----------

@pytest.mark.parametrize("minutes,expected", [
    ([0, 1, 2, 5, 6, 9], [(0, 3, 3), (5, 7, 2), (9, 10, 1)]),
    ([], []),
])
def test_runs_groups_consecutive_minutes(minutes, expected):
    ts = [S.replace(minute=m) for m in minutes]
    got = [(a.minute, b.minute, n) for a, b, n in runs(ts)]
    assert got == expected


def test_missing_runs_and_window_wording():
    present = {S.replace(minute=m) for m in (0, 1, 4)}
    gaps = missing_runs(present, S, S.replace(minute=6))
    assert [(a.minute, b.minute, n) for a, b, n in gaps] == [(2, 4, 2), (5, 6, 1)]
    assert fmt_window(at(3, 8), at(3, 20)) == "Tue 3 Mar 08:00–20:00 UTC"
    assert fmt_window(at(5, 0), at(6, 0)) == "all of Thu 5 Mar"
    assert fmt_window(at(3, 20), at(4, 0)) == "Tue 3 Mar 20:00–24:00 UTC"
