"""ToolRegistry and the restricted tools with the API mocked (a fake TechnohealthClient)."""

import json
import logging
from datetime import UTC, date, datetime, timedelta

import pytest

from agent.audit import AuditLog
from agent.tools import (
    DEFAULT_GRANTS,
    Tool,
    ToolError,
    ToolErrorCode,
    ToolRegistry,
    build_restricted_registry,
)
from agent.tools.models import PatientProfile, PatientRef
from agent.tools.technohealth import TechnohealthError
from sandbox.models import (
    Coverage,
    DailySummary,
    DoseEvent,
    Medication,
    Observation,
    Patient,
    SleepSession,
    WearPeriod,
)

S = datetime(2026, 3, 2, tzinfo=UTC)
E = datetime(2026, 3, 9, tzinfo=UTC)
WEEK = {
    "patient_id": "SYN-0001",
    "start_utc": "2026-03-02T00:00:00Z",
    "end_utc": "2026-03-09T00:00:00Z",
}
SECRET_VALUE = 123.456  # a distinctive observation value that must never appear in any log


def hr_rows():
    rows = [
        Observation(
            timestamp_utc=S + timedelta(minutes=m),
            device_id="FB-0001",
            modality="heart_rate",
            value=60.0 + (m % 5),
            unit="bpm",
        )
        for m in range(0, 600)
    ]
    rows[10] = rows[10].model_copy(update={"value": SECRET_VALUE})
    rows[20] = rows[20].model_copy(update={"quality": "artifact"})
    return rows


class FakeClient:
    """Stands in for the sandbox API. ``fail`` maps method name -> exception to raise."""

    def __init__(self, fail=None):
        self.calls = []
        self.fail = fail or {}

    def _go(self, name):
        self.calls.append(name)
        if name in self.fail:
            raise self.fail[name]

    def patient(self, pid):
        self._go("patient")
        return Patient(
            patient_id=pid,
            age_band="30-39",
            sex="F",
            baseline_rhr_bpm=60,
            chronotype_shift_h=0.0,
            activity_level=1.0,
            has_medications=True,
        )

    def daily_summary(self, pid, s, e):
        self._go("daily_summary")
        return [
            DailySummary(
                day=date(2026, 3, 2),
                resting_hr_bpm=60.0,
                steps_total=8000,
                sleep_minutes=420,
                hr_coverage_pct=97.0,
                doses_scheduled=2,
                doses_taken=2,
            )
        ]

    def coverage(self, pid, s, e):
        self._go("coverage")
        return (
            [Coverage(day=date(2026, 3, 2), modality="heart_rate", coverage_pct=97.0)],
            [WearPeriod(device_id="FB-0001", on_utc=S, off_utc=E)],
        )

    def sleep(self, pid, s, e):
        self._go("sleep")
        return [
            SleepSession(
                night_of=date(2026, 3, 2),
                start_utc=S,
                end_utc=S + timedelta(hours=7),
                minutes_asleep=400,
                minutes_awake=20,
                deep_min=70,
                light_min=250,
                rem_min=80,
                efficiency_pct=95.2,
            )
        ]

    def medications(self, pid, s, e):
        self._go("medications")
        return (
            [Medication(med_id="MED-A", name="placeholder", schedule=["08:00"])],
            [DoseEvent(med_id="MED-A", scheduled_utc=S + timedelta(hours=8), taken_utc=None)],
        )

    def observations(self, pid, modality, s, e):
        self._go("observations")
        return hr_rows() if modality == "heart_rate" else []


@pytest.fixture
def reg():
    return build_restricted_registry(FakeClient())


# ---- allowlist / permissions ----------


def test_default_grants_match_design():
    assert DEFAULT_GRANTS["load_patient_week"] == {
        "get_patient_profile",
        "get_daily_summary",
        "get_coverage",
        "get_sleep_sessions",
        "get_medications",
        "get_observations",
    }
    assert DEFAULT_GRANTS["investigate"] == {"get_signal_window"}


@pytest.mark.parametrize(
    "node,tool",
    [
        ("investigate", "get_observations"),  # LLM node trying a data tool
        ("investigate", "get_patient_profile"),
        ("load_patient_week", "get_signal_window"),
        ("detect_anomalies", "get_coverage"),  # node with no grants at all
        ("write_narrative", "get_sleep_sessions"),
    ],
)
def test_node_cannot_call_tool_it_is_not_granted(reg, node, tool):
    with pytest.raises(ToolError) as exc:
        reg.call(node, tool, WEEK)
    assert exc.value.code == ToolErrorCode.NOT_PERMITTED
    assert exc.value.record.status == "denied"
    assert reg.client.calls == []  # the tool never ran


def test_unknown_tool_is_rejected(reg):
    with pytest.raises(ToolError) as exc:
        reg.call("load_patient_week", "delete_patient", WEEK)
    assert exc.value.code == ToolErrorCode.UNKNOWN_TOOL


def test_llm_sees_only_granted_tools_and_no_injected_fields(reg):
    specs = reg.llm_specs("investigate")
    assert [s["name"] for s in specs] == ["get_signal_window"]
    props = specs[0]["input_schema"]["properties"]
    assert set(props) == {"modality", "start_utc", "end_utc"} and "patient_id" not in props
    assert reg.llm_specs("assemble_report") == []
    assert all(s["description"] for s in reg.llm_specs("load_patient_week"))


# ---- read-only ----------


def test_only_read_only_tools_can_be_registered():
    writer = Tool(
        name="write_note",
        description="x",
        input_model=PatientRef,
        output_model=PatientProfile,
        func=lambda c, i: None,
        kind="data",
        source="POST",
        read_only=False,
    )
    with pytest.raises(ValueError, match="read-only"):
        ToolRegistry(FakeClient(), tools=[writer], grants={})


def test_grants_must_reference_registered_tools():
    with pytest.raises(ValueError, match="unregistered"):
        ToolRegistry(FakeClient(), grants={"load_patient_week": {"get_everything"}})


# ---- inputs ----------


@pytest.mark.parametrize(
    "args",
    [
        {**WEEK, "patient_id": "P001"},  # not a synthetic id
        {**WEEK, "end_utc": "2026-03-10T00:00:00Z"},  # 8 days
        {**WEEK, "end_utc": "2026-03-01T00:00:00Z"},  # backwards
        {**WEEK, "start_utc": "2026-03-02T00:00:00"},  # naive datetime
        {**WEEK, "extra": 1},  # unknown field
    ],
)
def test_invalid_args_rejected_before_any_data_access(reg, args):
    with pytest.raises(ToolError) as exc:
        reg.call("load_patient_week", "get_daily_summary", args)
    assert exc.value.code == ToolErrorCode.INVALID_ARGS
    assert reg.client.calls == []


# ---- data tools ----------


def test_profile_drops_generator_parameters(reg):
    out = reg.call("load_patient_week", "get_patient_profile", {"patient_id": "SYN-0001"}).output
    dumped = out.model_dump()
    assert set(dumped) == {"patient_id", "age_band", "sex", "has_medications"}


@pytest.mark.parametrize(
    "tool,items",
    [
        ("get_daily_summary", 1),
        ("get_coverage", 1),
        ("get_sleep_sessions", 1),
        ("get_medications", 1),
    ],
)
def test_data_tools_return_typed_output_with_sizes(reg, tool, items):
    res = reg.call("load_patient_week", tool, WEEK)
    assert isinstance(res.output, reg._tools[tool].output_model)
    assert res.record.status == "ok" and res.record.result_items == items
    assert res.record.result_bytes > 0 and res.record.duration_ms >= 0


def test_empty_result_is_no_data_not_an_error(reg):
    res = reg.call("load_patient_week", "get_observations", {**WEEK, "modality": "eda"})
    assert res.record.status == "no_data" and res.record.result_items == 0


@pytest.mark.parametrize(
    "exc,code",
    [
        (TechnohealthError("x", 404), ToolErrorCode.NOT_FOUND),
        (TechnohealthError("x", 401), ToolErrorCode.UNAUTHORIZED),
        (TechnohealthError("x", 400), ToolErrorCode.OUT_OF_SCOPE),
        (TechnohealthError("x", 422), ToolErrorCode.INVALID_ARGS),
        (TechnohealthError("x", 503, retryable=True), ToolErrorCode.UNAVAILABLE),
        (TechnohealthError("timeout", None, retryable=True), ToolErrorCode.UNAVAILABLE),
    ],
)
def test_client_errors_map_to_tool_error_codes(exc, code):
    reg = build_restricted_registry(FakeClient(fail={"sleep": exc}))
    with pytest.raises(ToolError) as err:
        reg.call("load_patient_week", "get_sleep_sessions", WEEK)
    assert err.value.code == code and err.value.record.status == "error"
    assert err.value.as_payload()["error"] == code.value


def test_bug_inside_tool_is_audited_not_swallowed():
    reg = build_restricted_registry(FakeClient(fail={"coverage": KeyError("boom")}))
    with pytest.raises(ToolError) as err:
        reg.call("load_patient_week", "get_coverage", WEEK)
    assert err.value.code == ToolErrorCode.INTERNAL_ERROR
    assert reg.audit.events[-1]["error_code"] == "INTERNAL_ERROR"


# ---- investigation tool I-1 ----------


@pytest.fixture
def reg_with_week():
    reg = build_restricted_registry(FakeClient())
    hr = reg.call("load_patient_week", "get_observations", {**WEEK, "modality": "heart_rate"})
    reg.remember_week("SYN-0001", S, E, [hr])
    return reg


def window(start_min, end_min, modality="heart_rate"):
    return {
        "modality": modality,
        "start_utc": (S + timedelta(minutes=start_min)).isoformat(),
        "end_utc": (S + timedelta(minutes=end_min)).isoformat(),
    }


def test_signal_window_summarizes_from_memory(reg_with_week):
    calls_before = len(reg_with_week.client.calls)
    res = reg_with_week.call("investigate", "get_signal_window", window(0, 60), requested_by="llm")
    out = res.output
    assert out.n == 60 and out.coverage_pct == 100.0 and out.artifact_minutes == 1
    assert (
        out.max == SECRET_VALUE and out.source_ref == "tc-01" and out.tool_call_id == res.record.id
    )
    assert len(reg_with_week.client.calls) == calls_before  # no API call
    assert res.record.requested_by == "llm"


def test_signal_window_with_no_samples_is_a_normal_result(reg_with_week):
    out = reg_with_week.call("investigate", "get_signal_window", window(700, 760)).output
    assert out.n == 0 and out.mean is None and out.coverage_pct == 0.0


@pytest.mark.parametrize(
    "args",
    [
        window(0, 180),  # 3 h > 2 h
        window(60, 30),  # backwards
        window(-60, 30),  # starts before the week
        window(7 * 1440 - 30, 7 * 1440 + 30),  # ends after the week
    ],
)
def test_signal_window_out_of_scope(reg_with_week, args):
    with pytest.raises(ToolError) as exc:
        reg_with_week.call("investigate", "get_signal_window", args)
    assert exc.value.code == ToolErrorCode.OUT_OF_SCOPE


def test_llm_cannot_choose_the_patient(reg_with_week):
    with pytest.raises(ToolError) as exc:
        reg_with_week.call(
            "investigate", "get_signal_window", {**window(0, 60), "patient_id": "SYN-0002"}
        )
    assert exc.value.code == ToolErrorCode.INVALID_ARGS


def test_signal_window_needs_a_loaded_week(reg):
    with pytest.raises(ToolError) as exc:
        reg.call("investigate", "get_signal_window", window(0, 60))
    assert exc.value.code == ToolErrorCode.NO_DATA


def test_investigate_budget_is_four_calls_and_errors_count(reg_with_week):
    with pytest.raises(ToolError):
        reg_with_week.call("investigate", "get_signal_window", window(0, 300))  # invalid: counts
    for _ in range(3):
        reg_with_week.call("investigate", "get_signal_window", window(0, 60))
    with pytest.raises(ToolError) as exc:
        reg_with_week.call("investigate", "get_signal_window", window(0, 60))
    assert exc.value.code == ToolErrorCode.BUDGET_EXHAUSTED


def test_denied_calls_do_not_consume_budget(reg_with_week):
    for _ in range(3):
        with pytest.raises(ToolError):
            reg_with_week.call("investigate", "get_observations", WEEK)
    for _ in range(4):
        reg_with_week.call("investigate", "get_signal_window", window(0, 60))


# ---- audit log and logging ----------


def test_every_call_is_audited_with_required_fields(tmp_path):
    audit = AuditLog(tmp_path / "audit.jsonl", run_id="run-1")
    reg = build_restricted_registry(FakeClient(), audit=audit)
    reg.call("load_patient_week", "get_daily_summary", WEEK)
    with pytest.raises(ToolError):
        reg.call("investigate", "get_daily_summary", WEEK)
    lines = [json.loads(x) for x in (tmp_path / "audit.jsonl").read_text().splitlines()]
    assert [x["status"] for x in lines] == ["ok", "denied"]
    for x in lines:
        assert {
            "ts",
            "run_id",
            "event",
            "id",
            "node",
            "tool",
            "args",
            "status",
            "duration_ms",
        } <= set(x)
    assert lines[0]["result_items"] == 1 and lines[0]["result_bytes"] > 0
    assert lines[0]["args"]["patient_id"] == "SYN-0001"


def test_raw_patient_data_never_logged(tmp_path, caplog):
    caplog.set_level(logging.DEBUG, logger="agent")
    audit = AuditLog(tmp_path / "audit.jsonl")
    reg = build_restricted_registry(FakeClient(), audit=audit)
    hr = reg.call("load_patient_week", "get_observations", {**WEEK, "modality": "heart_rate"})
    reg.call("load_patient_week", "get_sleep_sessions", WEEK)
    reg.remember_week("SYN-0001", S, E, [hr])
    reg.call("investigate", "get_signal_window", window(0, 60))
    logged = (
        "\n".join(r.getMessage() for r in caplog.records) + (tmp_path / "audit.jsonl").read_text()
    )
    assert str(SECRET_VALUE) not in logged  # an observation value
    assert "minutes_asleep" not in logged and "400" not in logged  # sleep content
    assert all(r.levelno <= logging.INFO for r in caplog.records)
    assert caplog.records and all(r.getMessage().startswith("tool_call ") for r in caplog.records)
