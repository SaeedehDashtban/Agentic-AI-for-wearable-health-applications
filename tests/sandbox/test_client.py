from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient

from agent.tools.technohealth import (
    HttpTechnohealthClient,
    LocalTechnohealthClient,
    TechnohealthError,
)
from sandbox.api.main import create_app

S = datetime(2026, 3, 2, tzinfo=UTC)
E = datetime(2026, 3, 9, tzinfo=UTC)


@pytest.fixture(scope="module")
def clients(cohort_dir):
    http = HttpTechnohealthClient(http=TestClient(create_app(cohort_dir)), wait=lambda s: None)
    return http, LocalTechnohealthClient(cohort_dir)


def test_http_and_local_clients_agree(clients):
    http, local = clients
    assert http.list_patients() == local.list_patients()
    pid = "SYN-0009"
    assert http.patient(pid) == local.patient(pid)
    assert http.observations(pid, "heart_rate", S, E) == local.observations(pid, "heart_rate", S, E)
    assert http.aggregated(pid, "steps", S, E, "1d") == local.aggregated(pid, "steps", S, E, "1d")
    assert http.sleep(pid, S, E) == local.sleep(pid, S, E)
    assert http.medications(pid, S, E) == local.medications(pid, S, E)
    assert http.coverage(pid, S, E) == local.coverage(pid, S, E)
    assert http.daily_summary(pid, S, E) == local.daily_summary(pid, S, E)


def test_both_clients_enforce_the_7_day_window(clients):
    too_long = datetime(2026, 3, 10, tzinfo=UTC)
    for c in clients:
        with pytest.raises(TechnohealthError):
            c.sleep("SYN-0001", S, too_long)


def test_http_client_retries_injected_faults(cohort_dir):
    app = create_app(cohort_dir, faults="503:0.5", fault_seed=3)
    waits = []
    c = HttpTechnohealthClient(http=TestClient(app), wait=waits.append, max_attempts=10)
    assert len(c.list_patients()) == 10
    assert c.patient("SYN-0001").patient_id == "SYN-0001"
    statuses = [e["status"] for e in app.state.audit]
    assert 503 in statuses and statuses[-1] == 200 and len(waits) == statuses.count(503)


def test_http_client_gives_up_after_max_attempts(cohort_dir):
    c = HttpTechnohealthClient(
        http=TestClient(create_app(cohort_dir, faults="503:1.0")),
        wait=lambda s: None,
        max_attempts=3,
    )
    with pytest.raises(TechnohealthError, match="503"):
        c.list_patients()
