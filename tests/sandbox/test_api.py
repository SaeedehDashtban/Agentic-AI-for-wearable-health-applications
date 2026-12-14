import json

import pytest
from fastapi.testclient import TestClient

from sandbox.api.main import create_app

KEY = {"X-API-Key": "local-dev-key"}
WEEK = {"start": "2026-03-02T00:00:00Z", "end": "2026-03-09T00:00:00Z"}


@pytest.fixture(scope="module")
def client(cohort_dir):
    return TestClient(create_app(cohort_dir, api_key="local-dev-key"))


def test_health_needs_no_key(client):
    r = client.get("/health")
    assert r.status_code == 200 and r.json()["contract_version"] == "v0"


def test_endpoints_require_api_key(client):
    assert client.get("/v0/patients").status_code == 401
    assert client.get("/v0/patients", headers={"X-API-Key": "wrong"}).status_code == 401


def test_list_and_get_patient(client):
    ids = client.get("/v0/patients", headers=KEY).json()
    assert len(ids) == 10 and ids[0] == "SYN-0001"
    p = client.get("/v0/patients/SYN-0002", headers=KEY).json()
    assert p["patient_id"] == "SYN-0002" and p["has_medications"] is True


@pytest.mark.parametrize("method", ["post", "put", "patch", "delete"])
def test_writes_are_not_allowed(client, method):
    r = getattr(client, method)("/v0/patients/SYN-0001", headers=KEY)
    assert r.status_code == 405


def test_ground_truth_is_not_reachable(client):
    for path in [
        "/v0/patients/SYN-0002/labels",
        "/v0/labels",
        "/labels.json",
        "/v0/patients/SYN-0002/labels.json",
    ]:
        assert client.get(path, headers=KEY).status_code == 404
    assert "labels" not in json.dumps(client.get("/openapi.json").json()["paths"])


def test_window_limits(client):
    pid = "/v0/patients/SYN-0001/sleep"
    assert client.get(pid, headers=KEY, params=WEEK).status_code == 200
    too_long = {"start": "2026-03-01T00:00:00Z", "end": "2026-03-09T00:00:00Z"}
    assert client.get(pid, headers=KEY, params=too_long).status_code == 400
    backwards = {"start": WEEK["end"], "end": WEEK["start"]}
    assert client.get(pid, headers=KEY, params=backwards).status_code == 400


def test_unknown_patient_and_modality(client):
    assert client.get("/v0/patients/SYN-9999", headers=KEY).status_code == 404
    r = client.get(
        "/v0/patients/SYN-0001/observations",
        headers=KEY,
        params={"modality": "blood_glucose", **WEEK},
    )
    assert r.status_code == 422


def test_tachycardia_visible_in_hourly_aggregate(client):
    r = client.get(
        "/v0/patients/SYN-0002/observations",
        headers=KEY,
        params={
            "modality": "heart_rate",
            "resolution": "1h",
            "start": "2026-03-05T13:00:00Z",
            "end": "2026-03-05T16:00:00Z",
        },
    ).json()
    values = [i["value"] for i in r["items"]]
    assert values[1] > 140 and values[0] < 110 and values[2] < 110


def test_raw_observations_paginate(client):
    params = {"modality": "steps", "limit": 1000, **WEEK}
    first = client.get("/v0/patients/SYN-0001/observations", headers=KEY, params=params).json()
    assert len(first["items"]) == 1000 and first["next_offset"] == 1000


def test_missed_doses_and_data_gap_visible(client):
    doses = client.get("/v0/patients/SYN-0004/medications", headers=KEY, params=WEEK).json()[
        "doses"
    ]
    assert sum(d["taken_utc"] is None for d in doses) == 3
    cov = client.get("/v0/patients/SYN-0005/coverage", headers=KEY, params=WEEK).json()["coverage"]
    tue_hr = next(c for c in cov if c["day"] == "2026-03-03" and c["modality"] == "heart_rate")
    assert tue_hr["coverage_pct"] < 55


def test_daily_summary_shape(client):
    days = client.get("/v0/patients/SYN-0004/daily-summary", headers=KEY, params=WEEK).json()
    assert len(days) == 7 and days[0]["doses_scheduled"] == 2
    assert all(d["resting_hr_bpm"] is not None for d in days)


def test_audit_log_records_requests(cohort_dir, tmp_path):
    log = tmp_path / "audit.jsonl"
    c = TestClient(create_app(cohort_dir, audit_log=log))
    c.get("/v0/patients/SYN-0003/sleep", headers=KEY, params=WEEK)
    entry = json.loads(log.read_text().splitlines()[-1])
    assert entry["patient_id"] == "SYN-0003" and entry["status"] == 200
    assert entry["query"]["start"] == WEEK["start"]


def test_fault_injection(cohort_dir):
    c = TestClient(create_app(cohort_dir, faults="503:1.0"))
    assert c.get("/v0/patients", headers=KEY).status_code == 503
    assert c.get("/health").status_code == 200  # health is never faulted
