"""Mock Technohealth API (contract v0). Read-only, synthetic data only.

Run:  uvicorn sandbox.api.main:app --reload        (docs at http://localhost:8000/docs)

Environment:
  SANDBOX_DATA_DIR   generated cohort directory     (default data/synthetic/default)
  SANDBOX_API_KEY    dummy X-API-Key value (default local-dev-key; NOT a security control)
  SANDBOX_AUDIT_LOG  JSON-lines request log path     (default: none, in-memory only)
  SANDBOX_FAULTS     e.g. "429:0.1,503:0.05,latency:0.2" to inject failures (default: off)
  SANDBOX_FAULT_SEED seed for fault injection        (default 0)
"""

# No `from __future__ import annotations` here: FastAPI must resolve the dependency aliases
# defined inside create_app() at runtime.
import json
import os
import random
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Annotated

from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from sandbox.api.storage import CohortStore, NotFound
from sandbox.models import (
    CONTRACT_VERSION,
    AggregatedObservation,
    Coverage,
    DailySummary,
    Device,
    DoseEvent,
    Medication,
    Modality,
    Observation,
    Patient,
    Resolution,
    SleepSession,
    WearPeriod,
)

MAX_WINDOW = timedelta(days=7)
PAGE_MAX = 10080  # one week of 1-minute samples


class Health(BaseModel):
    status: str
    contract_version: str
    cohort: str
    generator_version: str


class ObservationPage(BaseModel):
    patient_id: str
    modality: str
    resolution: str
    items: list[Observation] | list[AggregatedObservation]
    next_offset: int | None


class MedicationView(BaseModel):
    medications: list[Medication]
    doses: list[DoseEvent]


class CoverageView(BaseModel):
    coverage: list[Coverage]
    wear_periods: list[WearPeriod]


def _parse_faults(spec: str) -> dict[str, float]:
    out = {}
    for part in filter(None, (p.strip() for p in spec.split(","))):
        kind, _, prob = part.partition(":")
        out[kind] = float(prob or 0)
    return out


def create_app(
    data_dir: str | Path | None = None,
    api_key: str | None = None,
    audit_log: str | Path | None = None,
    faults: str | None = None,
    fault_seed: int | None = None,
    sleep=time.sleep,
) -> FastAPI:
    store = CohortStore(data_dir or os.getenv("SANDBOX_DATA_DIR", "data/synthetic/default"))
    key = api_key or os.getenv("SANDBOX_API_KEY", "local-dev-key")
    log_path = audit_log or os.getenv("SANDBOX_AUDIT_LOG")
    fault_cfg = _parse_faults(faults if faults is not None else os.getenv("SANDBOX_FAULTS", ""))
    fault_rng = random.Random(
        fault_seed if fault_seed is not None else int(os.getenv("SANDBOX_FAULT_SEED", "0"))
    )

    app = FastAPI(
        title="Mock Technohealth API (sandbox)",
        version=CONTRACT_VERSION,
        description="Synthetic data only. Read-only. Contract v0: every endpoint and "
        "field is a design assumption, not the real Technohealth API.",
    )
    app.state.store, app.state.audit = store, []

    # -- cross-cutting: fault injection + audit log --
    @app.middleware("http")
    async def faults_and_audit(request: Request, call_next):
        started = time.monotonic()
        response = None
        if request.url.path != "/health" and fault_cfg:
            if fault_rng.random() < fault_cfg.get("latency", 0):
                sleep(1.0)
            if fault_rng.random() < fault_cfg.get("429", 0):
                response = JSONResponse(
                    {"detail": "injected rate limit"}, status_code=429, headers={"Retry-After": "1"}
                )
            elif fault_rng.random() < fault_cfg.get("503", 0):
                response = JSONResponse({"detail": "injected outage"}, status_code=503)
        if response is None:
            response = await call_next(request)
        parts = request.url.path.split("/")
        entry = {
            "ts": datetime.now(UTC).isoformat(timespec="seconds"),
            "method": request.method,
            "path": request.url.path,
            "query": dict(request.query_params),
            "patient_id": parts[3] if len(parts) > 3 and parts[2] == "patients" else None,
            "status": response.status_code,
            "ms": round((time.monotonic() - started) * 1000, 1),
        }
        app.state.audit.append(entry)
        if log_path:
            with open(log_path, "a") as f:
                f.write(json.dumps(entry) + "\n")
        return response

    # -- dependencies --
    def require_key(x_api_key: Annotated[str | None, Header()] = None) -> None:
        if x_api_key != key:
            raise HTTPException(401, "missing or invalid X-API-Key (sandbox dummy key)")

    def window(start: datetime, end: datetime) -> tuple[datetime, datetime]:
        start = start if start.tzinfo else start.replace(tzinfo=UTC)
        end = end if end.tzinfo else end.replace(tzinfo=UTC)
        if end <= start:
            raise HTTPException(400, "end must be after start")
        if end - start > MAX_WINDOW:
            raise HTTPException(400, "window longer than 7 days is not allowed")
        return start, end

    def known(patient_id: str) -> str:
        if patient_id not in store.list_patients():
            raise HTTPException(404, f"unknown patient {patient_id}")
        return patient_id

    Auth = Depends(require_key)
    Window = Annotated[tuple[datetime, datetime], Depends(window)]
    PatientId = Annotated[str, Depends(known)]

    # -- endpoints (GET only: any other method returns 405) --
    @app.get("/health", response_model=Health)
    def health():
        m = store.manifest
        return Health(
            status="ok",
            contract_version=CONTRACT_VERSION,
            cohort=m.cohort,
            generator_version=m.generator_version,
        )

    @app.get("/v0/patients", response_model=list[str], dependencies=[Auth])
    def list_patients():
        return store.list_patients()

    @app.get("/v0/patients/{patient_id}", response_model=Patient, dependencies=[Auth])
    def get_patient(patient_id: PatientId):
        return store.patient(patient_id)

    @app.get("/v0/patients/{patient_id}/devices", response_model=list[Device], dependencies=[Auth])
    def get_devices(patient_id: PatientId):
        return store.devices(patient_id)

    @app.get(
        "/v0/patients/{patient_id}/observations",
        response_model=ObservationPage,
        dependencies=[Auth],
    )
    def get_observations(
        patient_id: PatientId,
        modality: Modality,
        win: Window,
        resolution: Resolution = "1min",
        limit: Annotated[int, Query(ge=1, le=PAGE_MAX)] = PAGE_MAX,
        offset: Annotated[int, Query(ge=0)] = 0,
    ):
        start, end = win
        if resolution == "1min":
            items = store.observations(patient_id, modality, start, end)
        else:
            bucket = timedelta(hours=1) if resolution == "1h" else timedelta(days=1)
            items = store.aggregate(patient_id, modality, start, end, bucket)
        page = items[offset : offset + limit]
        nxt = offset + limit if offset + limit < len(items) else None
        return ObservationPage(
            patient_id=patient_id,
            modality=modality,
            resolution=resolution,
            items=page,
            next_offset=nxt,
        )

    @app.get(
        "/v0/patients/{patient_id}/sleep", response_model=list[SleepSession], dependencies=[Auth]
    )
    def get_sleep(patient_id: PatientId, win: Window):
        return store.sleep(patient_id, *win)

    @app.get(
        "/v0/patients/{patient_id}/medications", response_model=MedicationView, dependencies=[Auth]
    )
    def get_medications(patient_id: PatientId, win: Window):
        meds, doses = store.medications(patient_id, *win)
        return MedicationView(medications=meds, doses=doses)

    @app.get("/v0/patients/{patient_id}/coverage", response_model=CoverageView, dependencies=[Auth])
    def get_coverage(patient_id: PatientId, win: Window):
        return CoverageView(
            coverage=store.coverage(patient_id, *win),
            wear_periods=store.wear_periods(patient_id, *win),
        )

    @app.get(
        "/v0/patients/{patient_id}/daily-summary",
        response_model=list[DailySummary],
        dependencies=[Auth],
    )
    def get_daily_summary(patient_id: PatientId, win: Window):
        return store.daily_summary(patient_id, *win)

    @app.exception_handler(NotFound)
    async def not_found(_: Request, exc: NotFound):
        return JSONResponse({"detail": f"unknown patient {exc}"}, status_code=404)

    return app


def __getattr__(name: str):
    # `uvicorn sandbox.api.main:app` builds the app lazily, so importing this module
    # (e.g. in tests) does not require a generated cohort on disk.
    if name == "app":
        return create_app()
    raise AttributeError(name)
