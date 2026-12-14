"""Pattern 1 tests: the gateway enforces the policy, default-deny, and audits every decision."""

import json

import pytest
from policy_gateway import Policy, Principal, ToolsGateway, make_tools

from sandbox.synthetic_hr import Event, WeekSpec, generate_week

STORE = {
    "SYN-T01": generate_week(WeekSpec(seed=1, events=(Event("high_hr", 2, 10, 40, 150),))),
    "SYN-T02": generate_week(WeekSpec(seed=2)),
}
WINDOW = {"patient_id": "SYN-T01", "start": "2026-03-04T09:30", "end": "2026-03-04T11:00"}


def principal(node="investigate", agent="weekly-summary-agent", run="run-1"):
    return Principal(agent, node, run, "SYN-T01", on_behalf_of="dr.test")


@pytest.fixture
def gw(tmp_path):
    return ToolsGateway(Policy.load(), make_tools(STORE), audit_path=tmp_path / "audit.jsonl")


def test_granted_call_is_allowed_and_output_is_intercepted(gw):
    r = gw.call(principal(), "get_hr_window", WINDOW)
    assert r.ok and r.code == "OK"
    assert "device_serial" not in r.data                 # redacted by the response interceptor
    assert len(r.data["rows"]) == 18 and "truncated" not in r.data   # 90 min of 5-min rows


def test_long_responses_are_truncated(gw):
    window = {**WINDOW, "start": "2026-03-04T07:00", "end": "2026-03-04T11:00"}  # 48 rows
    gw.policy.output["max_rows"] = 10
    r = gw.call(principal(), "get_hr_window", window)
    assert len(r.data["rows"]) == 10 and r.data["truncated"] is True


@pytest.mark.parametrize("node, tool, args, code", [
    ("investigate", "get_week_stats", {"patient_id": "SYN-T01"}, "NOT_PERMITTED"),  # not granted
    ("some_other_node", "get_hr_window", WINDOW, "NOT_PERMITTED"),                 # no grant at all
    ("investigate", "delete_patient", {"patient_id": "SYN-T01"}, "UNKNOWN_TOOL"),
    ("investigate", "get_hr_window", {**WINDOW, "patient_id": "SYN-T02"}, "OUT_OF_SCOPE"),
    ("investigate", "get_hr_window", {**WINDOW, "end": "2026-03-05T00:00"}, "OUT_OF_SCOPE"),
    ("investigate", "get_hr_window", {**WINDOW, "end": WINDOW["start"]}, "OUT_OF_SCOPE"),
    ("investigate", "get_hr_window", {"patient_id": "SYN-T01"}, "INVALID_ARGS"),
    ("investigate", "get_hr_window", {**WINDOW, "sql": "DROP TABLE"}, "INVALID_ARGS"),
])
def test_denials(gw, node, tool, args, code):
    r = gw.call(principal(node=node), tool, args)
    assert not r.ok and r.code == code and r.data is None


def test_unregistered_agent_is_denied(gw):
    r = gw.call(principal(agent="rogue-agent"), "get_hr_window", WINDOW)
    assert r.code == "NOT_PERMITTED" and "not registered" in r.reason


def test_budget_is_per_node_and_per_run(gw):
    codes = [gw.call(principal(), "get_hr_window", WINDOW).code for _ in range(4)]
    assert codes == ["OK", "OK", "OK", "BUDGET_EXHAUSTED"]
    assert gw.call(principal(run="run-2"), "get_hr_window", WINDOW).ok   # a new run, a new budget


def test_discovery_shows_only_granted_tools(gw):
    assert [t["name"] for t in gw.list_tools(principal())] == ["get_hr_window"]
    loader = principal(node="load_patient_week")
    assert [t["name"] for t in gw.list_tools(loader)] == ["get_week_stats"]
    assert gw.list_tools(principal(agent="rogue-agent")) == []
    schema = gw.list_tools(principal())[0]["input_schema"]
    assert set(schema["required"]) == {"patient_id", "start", "end"}


def test_every_decision_is_audited_without_patient_data(gw):
    gw.call(principal(), "get_hr_window", WINDOW)
    gw.call(principal(), "get_hr_window", {**WINDOW, "patient_id": "SYN-T02"})
    lines = [json.loads(x) for x in gw.audit_path.read_text().splitlines()]
    assert [x["decision"] for x in lines] == ["allow", "deny"]
    assert lines[1]["code"] == "OUT_OF_SCOPE" and lines[1]["principal"]["on_behalf_of"] == "dr.test"
    assert lines[0]["result_size"] > 0
    assert "bpm" not in gw.audit_path.read_text()        # returned rows are never logged


def test_policy_file_rejects_unknown_sections(tmp_path):
    bad = tmp_path / "policy.toml"
    from policy_gateway import POLICY_PATH

    bad.write_text(POLICY_PATH.read_text() + "\n[allow_everything]\nenabled = true\n")
    # a typo'd or sneaky section must fail loudly, not be ignored
    with pytest.raises(ValueError, match="allow_everything"):
        Policy.load(bad)
