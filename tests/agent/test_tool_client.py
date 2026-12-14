"""HttpTechnohealthClient with the API fully mocked (httpx.MockTransport): config, retries,
timeouts, error statuses, read-only."""

import httpx
import pytest

from agent import config
from agent.tools.technohealth import HttpTechnohealthClient, TechnohealthError

PROFILE = {
    "patient_id": "SYN-0001",
    "age_band": "30-39",
    "sex": "F",
    "baseline_rhr_bpm": 60,
    "chronotype_shift_h": 0.0,
    "activity_level": 1.0,
    "has_medications": False,
}


def client_with(handler, **kw):
    methods = []

    def recording(request):
        methods.append(request.method)
        return handler(request)

    http = httpx.Client(base_url="http://sandbox.test", transport=httpx.MockTransport(recording))
    return HttpTechnohealthClient(http=http, wait=lambda s: None, **kw), methods


def test_base_url_key_and_timeout_come_from_env(monkeypatch):
    monkeypatch.setenv("TECHNOHEALTH_BASE_URL", "http://example.test:9000")
    monkeypatch.setenv("SANDBOX_API_KEY", "k-123")
    monkeypatch.setenv("TECHNOHEALTH_TIMEOUT_S", "7.5")
    c = HttpTechnohealthClient.from_env()
    assert str(c.http.base_url).startswith("http://example.test:9000")
    assert c.headers == {"X-API-Key": "k-123"}
    assert c.timeout_s == 7.5 and c.http.timeout.read == 7.5


def test_defaults_when_env_missing(monkeypatch):
    for var in ("TECHNOHEALTH_BASE_URL", "SANDBOX_API_KEY", "TECHNOHEALTH_TIMEOUT_S"):
        monkeypatch.delenv(var, raising=False)
    c = HttpTechnohealthClient.from_env()
    assert str(c.http.base_url).startswith(config.TECHNOHEALTH_BASE_URL_DEFAULT)
    assert c.timeout_s == config.TECHNOHEALTH_TIMEOUT_S


def test_sends_api_key_and_parses_response():
    seen = {}

    def handler(request):
        seen["key"] = request.headers.get("X-API-Key")
        seen["path"] = request.url.path
        return httpx.Response(200, json=PROFILE)

    c, _ = client_with(handler, api_key="local-dev-key")
    assert c.patient("SYN-0001").patient_id == "SYN-0001"
    assert seen == {"key": "local-dev-key", "path": "/v0/patients/SYN-0001"}


def test_retries_503_then_succeeds():
    responses = iter([httpx.Response(503), httpx.Response(429), httpx.Response(200, json=PROFILE)])
    c, methods = client_with(lambda r: next(responses))
    assert c.patient("SYN-0001").age_band == "30-39"
    assert len(methods) == 3


def test_retries_timeouts_then_raises_retryable_error():
    def handler(request):
        raise httpx.ReadTimeout("slow", request=request)

    c, methods = client_with(handler, max_attempts=3)
    with pytest.raises(TechnohealthError) as exc:
        c.patient("SYN-0001")
    assert exc.value.status_code is None and exc.value.retryable
    assert len(methods) == 3


@pytest.mark.parametrize("status", [400, 401, 404, 422])
def test_client_errors_are_not_retried(status):
    c, methods = client_with(lambda r: httpx.Response(status))
    with pytest.raises(TechnohealthError) as exc:
        c.patient("SYN-0001")
    assert exc.value.status_code == status and not exc.value.retryable
    assert len(methods) == 1


def test_client_only_ever_sends_get():
    def handler(request):
        if request.url.path.endswith("/sleep"):
            return httpx.Response(200, json=[])
        if request.url.path.endswith("/medications"):
            return httpx.Response(200, json={"medications": [], "doses": []})
        if request.url.path.endswith("/coverage"):
            return httpx.Response(200, json={"coverage": [], "wear_periods": []})
        if request.url.path.endswith("/observations"):
            return httpx.Response(200, json={"items": [], "next_offset": None})
        if request.url.path.endswith("/daily-summary"):
            return httpx.Response(200, json=[])
        return httpx.Response(200, json=PROFILE)

    from datetime import UTC, datetime

    s, e = datetime(2026, 3, 2, tzinfo=UTC), datetime(2026, 3, 9, tzinfo=UTC)
    c, methods = client_with(handler)
    c.patient("SYN-0001")
    c.daily_summary("SYN-0001", s, e)
    c.coverage("SYN-0001", s, e)
    c.sleep("SYN-0001", s, e)
    c.medications("SYN-0001", s, e)
    c.observations("SYN-0001", "heart_rate", s, e)
    assert methods and set(methods) == {"GET"}
