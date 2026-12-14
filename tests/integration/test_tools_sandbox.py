"""Integration test: the restricted tools against the *running* sandbox (docker compose).

Not part of the default test run or CI. Run with:
    docker compose up -d
    pytest -m integration
"""

from datetime import UTC, datetime

import httpx
import pytest

from agent.audit import AuditLog
from agent.tools import ToolError, ToolErrorCode, build_restricted_registry
from agent.tools.technohealth import HttpTechnohealthClient

pytestmark = pytest.mark.integration

WEEK = {
    "patient_id": "SYN-0009",
    "start_utc": "2026-03-02T00:00:00Z",
    "end_utc": "2026-03-09T00:00:00Z",
}


@pytest.fixture(scope="module")
def client():
    c = HttpTechnohealthClient.from_env(max_attempts=2)
    try:
        c.http.get("/health", timeout=3).raise_for_status()
    except httpx.HTTPError:
        pytest.skip(f"sandbox not reachable at {c.http.base_url} (run: docker compose up -d)")
    return c


def test_restricted_tools_against_running_sandbox(client, tmp_path):
    audit = AuditLog(tmp_path / "audit.jsonl", run_id="integration")
    reg = build_restricted_registry(client, audit=audit)
    node = "load_patient_week"

    profile = reg.call(node, "get_patient_profile", {"patient_id": "SYN-0009"}).output
    assert profile.has_medications and "baseline_rhr_bpm" not in profile.model_dump()
    assert len(reg.call(node, "get_daily_summary", WEEK).output.items) == 7
    assert len(reg.call(node, "get_sleep_sessions", WEEK).output.items) == 7
    doses = reg.call(node, "get_medications", WEEK).output.doses
    assert len(doses) == 14 and sum(d.taken_utc is None for d in doses) == 2
    assert reg.call(node, "get_coverage", WEEK).output.coverage
    series = [
        reg.call(node, "get_observations", {**WEEK, "modality": m}) for m in ("heart_rate", "steps")
    ]
    assert all(s.output.items for s in series)

    reg.remember_week(
        "SYN-0009", datetime(2026, 3, 2, tzinfo=UTC), datetime(2026, 3, 9, tzinfo=UTC), series
    )
    hr = reg.call(
        "investigate",
        "get_signal_window",
        {
            "modality": "heart_rate",
            "start_utc": "2026-03-02T10:00:00Z",
            "end_utc": "2026-03-02T10:40:00Z",
        },
        requested_by="llm",
    ).output
    assert hr.n == 40 and hr.mean > 130  # the injected tachycardia episode

    with pytest.raises(ToolError) as exc:
        reg.call(node, "get_patient_profile", {"patient_id": "SYN-9999"})
    assert exc.value.code == ToolErrorCode.NOT_FOUND

    lines = (tmp_path / "audit.jsonl").read_text().splitlines()
    assert len(lines) == len(reg.records) == 9
