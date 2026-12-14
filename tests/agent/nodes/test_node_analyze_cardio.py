"""Node analyze_cardio, the "vitals" analyzer (design §2.5 #3a)."""

import json
import shutil
from datetime import UTC, datetime

import pytest

from agent.audit import AuditLog
from agent.graph import RunContext, resolve, run_node, run_until
from agent.state import AgentState, RunConfig
from agent.tools import build_restricted_registry
from agent.tools.technohealth import LocalTechnohealthClient

S, E = datetime(2026, 3, 2, tzinfo=UTC), datetime(2026, 3, 9, tzinfo=UTC)


def cardio_for(client, pid):
    ctx = RunContext(registry=build_restricted_registry(client), audit=AuditLog())
    st = AgentState(config=RunConfig(run_id="t", patient_id=pid, window_start=S, window_end=E))
    return run_until("analyze_cardio", st, ctx)


def metric(result, name):
    return next(m for m in result.metrics if m.name == name)


@pytest.mark.parametrize("pid", [f"SYN-{i:04d}" for i in range(1, 11)])
def test_resting_hr_baseline_matches_generator_design(local_client, cohort_dir, pid):
    """Ground truth read in the TEST only; the agent never sees generator parameters."""
    truth = json.loads((cohort_dir / pid / "patient.json").read_text())["baseline_rhr_bpm"]
    hr = cardio_for(local_client, pid).domain_results["heart_rate"]
    assert abs(hr.baselines["resting_hr_median"] - truth) <= 2


def test_syn_0009_resting_hr(local_client):
    hr = cardio_for(local_client, "SYN-0009").domain_results["heart_rate"]
    # 65.0 = the generator's true baseline. The design example (65.3) used the sandbox's plain
    # 00:00-06:00 window, which counted awake minutes on Tue (woke 05:29); regenerate it in W5-01.
    assert metric(hr, "resting_hr_mean").value == 65.0
    assert metric(hr, "resting_hr_mean").scope == "6 of 7 days, asleep 00:00-06:00"
    assert hr.daily_features["2026-03-06"]["resting_hr"] is None  # night gap, not guessed
    assert metric(hr, "resting_hr_mean").evidence_ref == "tc-06"


def with_rules(client, pid, **cardio):
    """Run the nodes with modified cardio thresholds (rules.json stays untouched)."""
    from agent.rules import load_rules

    base = load_rules()
    rules = base.model_copy(update={"cardio": base.cardio.model_copy(update=cardio)})
    ctx = RunContext(registry=build_restricted_registry(client), audit=AuditLog(), rules=rules)
    st = AgentState(config=RunConfig(run_id="t", patient_id=pid, window_start=S, window_end=E))
    return run_until("analyze_cardio", st, ctx).domain_results["heart_rate"]


def test_late_bedtime_does_not_inflate_resting_hr(local_client):
    """SYN-0003 goes to bed at 02:44-03:44 on 3 nights. Awake minutes must not count."""
    hr = cardio_for(local_client, "SYN-0003").domain_results["heart_rate"]
    resting = [f["resting_hr"] for f in hr.daily_features.values()]
    assert max(resting) - min(resting) < 1.5  # steady while asleep (true baseline 62)
    old = with_rules(local_client, "SYN-0003", resting_hr_method="night_window")
    old_resting = [f["resting_hr"] for f in old.daily_features.values()]
    assert max(old_resting) > 70  # the original definition is inflated by awake minutes


def test_night_window_method_reproduces_design_definition(local_client):
    hr = with_rules(local_client, "SYN-0009", resting_hr_method="night_window")
    assert metric(hr, "resting_hr_mean").value == 65.3  # matches the design example
    assert metric(hr, "resting_hr_mean").scope.endswith("00:00-06:00")


def test_thresholds_come_from_rules_not_code(local_client):
    hr = with_rules(local_client, "SYN-0002", high_hr_bpm=145)  # rest ~150, exercise ~141
    assert [e["start_utc"][:16] for e in hr.events] == ["2026-03-05T14:00"]
    assert with_rules(local_client, "SYN-0002", min_run_minutes=61).events == []


def test_high_hr_runs_carry_steps_to_separate_rest_from_exercise(local_client):
    hr = cardio_for(local_client, "SYN-0002").domain_results["heart_rate"]
    runs = {e["start_utc"][:16]: e for e in hr.events}
    assert set(runs) == {"2026-03-03T18:00", "2026-03-05T14:00"}
    rest, exercise = runs["2026-03-05T14:00"], runs["2026-03-03T18:00"]
    assert rest["kind"] == "hr_high_run" and rest["duration_min"] == 60
    assert rest["steps_per_min_mean"] == 0.0 and rest["hr_mean"] >= 140
    assert exercise["steps_per_min_mean"] > 100 and exercise["duration_min"] == 45
    assert rest["evidence_refs"] == ["tc-06", "tc-07"]


def test_low_hr_run_and_elevated_resting_days(local_client):
    hr = cardio_for(local_client, "SYN-0006").domain_results["heart_rate"]
    (low,) = hr.events
    assert low["kind"] == "hr_low_run" and low["start_utc"].startswith("2026-03-07T02:00")
    assert low["duration_min"] == 45 and low["hr_min"] < 40
    base = hr.baselines["resting_hr_median"]
    elevated = [d for d, f in hr.daily_features.items() if f["resting_hr"] >= base + 10]
    assert elevated == ["2026-03-05", "2026-03-06"]  # analyzer exposes it; detector decides


def test_artifacts_excluded_so_flatline_gives_no_event(local_client):
    hr = cardio_for(local_client, "SYN-0008").domain_results["heart_rate"]
    assert hr.events == [] and hr.status == "no_findings"


def test_normal_week_has_no_candidate_events(local_client):
    hr = cardio_for(local_client, "SYN-0001").domain_results["heart_rate"]
    assert hr.events == [] and metric(hr, "days_with_resting_hr").value == 7


def test_ignores_generator_parameters_fr6(cohort_dir, tmp_path):
    """Perturbing the generator's settings on disk must not change the analysis."""
    copy = tmp_path / "cohort"
    shutil.copytree(cohort_dir, copy)
    p = copy / "SYN-0002" / "patient.json"
    data = json.loads(p.read_text())
    data.update(baseline_rhr_bpm=99, chronotype_shift_h=5.0, activity_level=3.0)
    p.write_text(json.dumps(data))
    a = cardio_for(LocalTechnohealthClient(cohort_dir), "SYN-0002").domain_results
    b = cardio_for(LocalTechnohealthClient(copy), "SYN-0002").domain_results
    assert a == b


def test_unusable_domain_is_insufficient_data(local_client):
    ctx = RunContext(registry=build_restricted_registry(local_client), audit=AuditLog())
    st = run_until("assess_data_quality", AgentState(config=RunConfig(
        run_id="t", patient_id="SYN-0001", window_start=S, window_end=E)), ctx)
    dq = st.data_quality.model_copy(update={"usable_domains": {"activity"}})
    hr = run_node(resolve("vitals"), st.model_copy(update={"data_quality": dq}),
                  ctx).domain_results["heart_rate"]
    assert hr.status == "insufficient_data"


def test_internal_error_degrades_to_insufficient_data(local_client, monkeypatch):
    from agent.nodes import analyze_cardio as mod

    monkeypatch.setattr(mod, "compute_cardio", lambda s, c: 1 / 0)
    st = cardio_for(local_client, "SYN-0001")
    assert st.domain_results["heart_rate"].status == "insufficient_data"
    assert any("ZeroDivisionError" in e for e in st.errors) and st.status.value == "running"
