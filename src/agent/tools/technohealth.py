"""Read-only Technohealth client used by the agent's tools.

The agent depends only on ``TechnohealthClient``. Implementations:
- ``HttpTechnohealthClient``: talks to the mock API in sandbox/ (or, later, a real endpoint with
  the same v0 contract). Retries 429/503 with exponential backoff.
- ``LocalTechnohealthClient``: reads a generated cohort directly; fast, offline tests.
A future ``RealTechnohealthClient`` would map the real platform's shapes onto these models.
"""

from __future__ import annotations

import os
import time
from collections.abc import Callable
from datetime import datetime, timedelta
from typing import Protocol

import httpx

from agent import config
from agent.llm import backoff_delay
from sandbox.api.storage import CohortStore
from sandbox.models import (
    AggregatedObservation,
    Coverage,
    DailySummary,
    Device,
    DoseEvent,
    Medication,
    Observation,
    Patient,
    SleepSession,
    WearPeriod,
)


class TechnohealthError(RuntimeError):
    """A failed data request. ``status_code`` is None for timeouts / connection errors."""

    def __init__(self, message: str, status_code: int | None = None, retryable: bool = False):
        super().__init__(message)
        self.status_code = status_code
        self.retryable = retryable


class TechnohealthClient(Protocol):
    def list_patients(self) -> list[str]: ...
    def patient(self, patient_id: str) -> Patient: ...
    def devices(self, patient_id: str) -> list[Device]: ...
    def observations(
        self, patient_id: str, modality: str, start: datetime, end: datetime
    ) -> list[Observation]: ...
    def aggregated(
        self, patient_id: str, modality: str, start: datetime, end: datetime, resolution: str
    ) -> list[AggregatedObservation]: ...
    def sleep(self, patient_id: str, start: datetime, end: datetime) -> list[SleepSession]: ...
    def medications(
        self, patient_id: str, start: datetime, end: datetime
    ) -> tuple[list[Medication], list[DoseEvent]]: ...
    def coverage(
        self, patient_id: str, start: datetime, end: datetime
    ) -> tuple[list[Coverage], list[WearPeriod]]: ...
    def daily_summary(
        self, patient_id: str, start: datetime, end: datetime
    ) -> list[DailySummary]: ...


def _iso(dt: datetime) -> str:
    return dt.isoformat().replace("+00:00", "Z")


class HttpTechnohealthClient:
    """Read-only HTTP client (GET only). ``http`` is any httpx-compatible client, e.g. a FastAPI
    TestClient or ``httpx.Client(transport=httpx.MockTransport(...))`` for offline tests."""

    RETRYABLE = {429, 503}

    def __init__(
        self,
        base_url: str = config.TECHNOHEALTH_BASE_URL_DEFAULT,
        api_key: str = config.SANDBOX_API_KEY_DEFAULT,
        http=None,
        max_attempts: int = config.TECHNOHEALTH_MAX_ATTEMPTS,
        base_delay_s: float = config.TECHNOHEALTH_BACKOFF_BASE_S,
        wait: Callable[[float], None] = time.sleep,
        timeout_s: float = config.TECHNOHEALTH_TIMEOUT_S,
    ):
        if http is None:
            http = httpx.Client(base_url=base_url, timeout=httpx.Timeout(timeout_s))
        self.http, self.max_attempts, self.base_delay_s, self._wait = (
            http,
            max_attempts,
            base_delay_s,
            wait,
        )
        self.timeout_s = timeout_s
        self.headers = {"X-API-Key": api_key}

    @classmethod
    def from_env(cls, **overrides) -> HttpTechnohealthClient:
        """Build from .env / environment: TECHNOHEALTH_BASE_URL, SANDBOX_API_KEY,
        TECHNOHEALTH_TIMEOUT_S (defaults in agent.config)."""
        kwargs = {
            "base_url": os.getenv("TECHNOHEALTH_BASE_URL") or config.TECHNOHEALTH_BASE_URL_DEFAULT,
            "api_key": os.getenv("SANDBOX_API_KEY") or config.SANDBOX_API_KEY_DEFAULT,
            "timeout_s": float(
                os.getenv("TECHNOHEALTH_TIMEOUT_S") or config.TECHNOHEALTH_TIMEOUT_S
            ),
        }
        kwargs.update(overrides)
        return cls(**kwargs)

    def _get(self, path: str, **params):
        """The only network method: GET with retries on 429/503, timeouts and connection errors."""
        for attempt in range(1, self.max_attempts + 1):
            last = attempt == self.max_attempts
            try:
                r = self.http.get(path, params=params, headers=self.headers)
            except httpx.TransportError as exc:  # timeout, connection refused, DNS, ...
                if last:
                    raise TechnohealthError(
                        f"GET {path} failed: {type(exc).__name__}", None, retryable=True
                    ) from exc
                self._wait(backoff_delay(attempt, self.base_delay_s, 30.0))
                continue
            if r.status_code in self.RETRYABLE and not last:
                self._wait(backoff_delay(attempt, self.base_delay_s, 30.0))
                continue
            if r.status_code != 200:
                raise TechnohealthError(
                    f"GET {path} -> {r.status_code}",
                    r.status_code,
                    retryable=r.status_code in self.RETRYABLE,
                )
            return r.json()
        raise AssertionError("unreachable")  # pragma: no cover

    def _win(self, start: datetime, end: datetime) -> dict:
        return {"start": _iso(start), "end": _iso(end)}

    def list_patients(self) -> list[str]:
        return self._get("/v0/patients")

    def patient(self, patient_id: str) -> Patient:
        return Patient(**self._get(f"/v0/patients/{patient_id}"))

    def devices(self, patient_id: str) -> list[Device]:
        return [Device(**d) for d in self._get(f"/v0/patients/{patient_id}/devices")]

    def _pages(self, patient_id: str, modality: str, start, end, resolution: str) -> list[dict]:
        items, offset = [], 0
        while offset is not None:
            page = self._get(
                f"/v0/patients/{patient_id}/observations",
                modality=modality,
                resolution=resolution,
                offset=offset,
                **self._win(start, end),
            )
            items += page["items"]
            offset = page["next_offset"]
        return items

    def observations(self, patient_id, modality, start, end) -> list[Observation]:
        return [Observation(**o) for o in self._pages(patient_id, modality, start, end, "1min")]

    def aggregated(
        self, patient_id, modality, start, end, resolution
    ) -> list[AggregatedObservation]:
        return [
            AggregatedObservation(**o)
            for o in self._pages(patient_id, modality, start, end, resolution)
        ]

    def sleep(self, patient_id, start, end) -> list[SleepSession]:
        return [
            SleepSession(**s)
            for s in self._get(f"/v0/patients/{patient_id}/sleep", **self._win(start, end))
        ]

    def medications(self, patient_id, start, end):
        v = self._get(f"/v0/patients/{patient_id}/medications", **self._win(start, end))
        return [Medication(**m) for m in v["medications"]], [DoseEvent(**d) for d in v["doses"]]

    def coverage(self, patient_id, start, end):
        v = self._get(f"/v0/patients/{patient_id}/coverage", **self._win(start, end))
        return (
            [Coverage(**c) for c in v["coverage"]],
            [WearPeriod(**w) for w in v["wear_periods"]],
        )

    def daily_summary(self, patient_id, start, end) -> list[DailySummary]:
        return [
            DailySummary(**d)
            for d in self._get(f"/v0/patients/{patient_id}/daily-summary", **self._win(start, end))
        ]


MAX_WINDOW = timedelta(days=7)


def _check_window(start: datetime, end: datetime) -> None:
    """Same least-privilege rule as the API: a window of at most 7 days."""
    if end <= start or end - start > MAX_WINDOW:
        raise TechnohealthError("window must be > 0 and at most 7 days", status_code=400)


class LocalTechnohealthClient:
    """Reads a generated cohort directly (same results and limits as the HTTP client)."""

    def __init__(self, data_dir: str):
        self.store = CohortStore(data_dir)

    def list_patients(self):
        return self.store.list_patients()

    def patient(self, patient_id):
        return self.store.patient(patient_id)

    def devices(self, patient_id):
        return self.store.devices(patient_id)

    def observations(self, patient_id, modality, start, end):
        _check_window(start, end)
        return self.store.observations(patient_id, modality, start, end)

    def aggregated(self, patient_id, modality, start, end, resolution):
        _check_window(start, end)
        bucket = timedelta(hours=1) if resolution == "1h" else timedelta(days=1)
        return self.store.aggregate(patient_id, modality, start, end, bucket)

    def sleep(self, patient_id, start, end):
        _check_window(start, end)
        return self.store.sleep(patient_id, start, end)

    def medications(self, patient_id, start, end):
        _check_window(start, end)
        return self.store.medications(patient_id, start, end)

    def coverage(self, patient_id, start, end):
        _check_window(start, end)
        return (
            self.store.coverage(patient_id, start, end),
            self.store.wear_periods(patient_id, start, end),
        )

    def daily_summary(self, patient_id, start, end):
        _check_window(start, end)
        return self.store.daily_summary(patient_id, start, end)
