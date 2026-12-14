"""Graph runner contract + CLI (design §2.4: nodes write only their declared fields)."""

import json
from datetime import UTC, datetime

import pytest

from agent.__main__ import main
from agent.audit import AuditLog
from agent.graph import NodeContractError, NodeSpec, RunContext, resolve, run_node, run_until
from agent.state import AgentState, RunConfig
from agent.tools import build_restricted_registry

S, E = datetime(2026, 3, 2, tzinfo=UTC), datetime(2026, 3, 9, tzinfo=UTC)


def state(pid="SYN-0001"):
    return AgentState(config=RunConfig(run_id="t", patient_id=pid, window_start=S, window_end=E))


def test_aliases_resolve_to_design_names():
    assert resolve("validate_and_clean").name == "assess_data_quality"
    assert resolve("vitals").name == "analyze_cardio"
    with pytest.raises(KeyError):
        resolve("nope")


def test_undeclared_write_is_rejected():
    rogue = NodeSpec("rogue", lambda s, c: {"anomalies": []}, reads=frozenset(),
                     writes=frozenset({"data_quality"}))
    with pytest.raises(NodeContractError, match="undeclared"):
        run_node(rogue, state(), RunContext(registry=None, audit=AuditLog()))


def test_missing_input_is_rejected():
    with pytest.raises(NodeContractError, match="missing inputs"):
        run_node(resolve("assess_data_quality"), state(),
                 RunContext(registry=None, audit=AuditLog()))


def test_run_until_stops_after_failure(local_client):
    ctx = RunContext(registry=build_restricted_registry(local_client), audit=AuditLog())
    st = run_until("analyze_cardio", state("SYN-9999"), ctx)
    assert st.status.value == "failed" and st.data_quality is None
    events = [e["event"] + ":" + e.get("node", "") for e in ctx.audit.events
              if e["event"].startswith("node")]
    assert events == ["node_started:scope_gate", "node_finished:scope_gate",
                      "node_started:load_patient_week", "node_finished:load_patient_week"]


def test_audit_records_each_node_with_duration(local_client):
    ctx = RunContext(registry=build_restricted_registry(local_client), audit=AuditLog())
    run_until("analyze_cardio", state(), ctx)
    finished = [e for e in ctx.audit.events if e["event"] == "node_finished"]
    assert [e["node"] for e in finished] == [
        "scope_gate", "load_patient_week", "assess_data_quality", "analyze_cardio"]
    assert all(e["duration_ms"] >= 0 for e in finished)


def test_cli_runs_each_node_alone(cohort_dir, tmp_path, capsys, monkeypatch):
    monkeypatch.chdir(tmp_path)  # outputs/ goes to the temp dir
    s1, s2 = tmp_path / "load.json", tmp_path / "dq.json"
    assert main(["node", "load_patient_week", "--patient", "SYN-0001", "--local",
                 str(cohort_dir), "--save-state", str(s1)]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["output"]["rows_per_stream"]["sleep_sessions"] == 7
    assert "timestamp_utc" not in json.dumps(out)  # summary, no raw rows

    assert main(["node", "validate_and_clean", "--from-state", str(s1), "--local",
                 str(cohort_dir), "--save-state", str(s2)]) == 0
    assert json.loads(capsys.readouterr().out)["output"]["issues"] == []

    assert main(["node", "vitals", "--from-state", str(s2), "--local", str(cohort_dir)]) == 0
    hr = json.loads(capsys.readouterr().out)["output"]
    assert hr["baselines"]["resting_hr_median"] == 60.0
