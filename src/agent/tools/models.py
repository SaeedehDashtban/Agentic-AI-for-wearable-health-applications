"""Typed inputs/outputs of the restricted tool set (design §3, P1: D-1..D-6 + I-1).

Pydantic models are the single source of truth: the JSON schemas the LLM sees are generated from
them (``model_json_schema()``), so docs, validation and prompts cannot drift apart.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from enum import StrEnum
from typing import Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator

from sandbox.models import (
    Coverage,
    DailySummary,
    DoseEvent,
    Medication,
    Modality,
    Observation,
    SleepSession,
    WearPeriod,
)

MAX_WEEK = timedelta(days=7)
MAX_SIGNAL_WINDOW = timedelta(hours=2)


class ToolErrorCode(StrEnum):
    INVALID_ARGS = "INVALID_ARGS"
    OUT_OF_SCOPE = "OUT_OF_SCOPE"
    NOT_FOUND = "NOT_FOUND"
    UNAUTHORIZED = "UNAUTHORIZED"
    UNAVAILABLE = "UNAVAILABLE"
    BUDGET_EXHAUSTED = "BUDGET_EXHAUSTED"
    UNKNOWN_TOOL = "UNKNOWN_TOOL"
    NOT_PERMITTED = "NOT_PERMITTED"  # node is not granted this tool (registry allowlist)
    NO_DATA = "NO_DATA"
    INTERNAL_ERROR = "INTERNAL_ERROR"


class ToolError(RuntimeError):
    """A tool call that did not produce a result. ``record`` is set by the registry."""

    def __init__(self, code: ToolErrorCode, message: str, retryable: bool = False):
        super().__init__(f"{code.value}: {message}")
        self.code, self.message, self.retryable = code, message, retryable
        self.record = None

    def as_payload(self) -> dict:
        """The structured error returned to the LLM (design §3.3 ``tool_error``)."""
        return {"error": self.code.value, "message": self.message, "retryable": self.retryable}


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


def _utc(dt: datetime) -> datetime:
    return dt.astimezone(UTC)


# ---- inputs -------------------------------------------------------------------------------------


class PatientRef(_Strict):
    patient_id: str = Field(pattern=r"^SYN-\d{4}$", description="Synthetic patient id")


class WeekWindow(PatientRef):
    """Injected by code from the run config, never chosen by the LLM."""

    start_utc: AwareDatetime
    end_utc: AwareDatetime

    @model_validator(mode="after")
    def _check(self):
        if self.end_utc <= self.start_utc:
            raise ValueError("end_utc must be after start_utc")
        if self.end_utc - self.start_utc > MAX_WEEK:
            raise ValueError("window longer than 7 days")
        return self

    def as_utc(self) -> tuple[datetime, datetime]:
        return _utc(self.start_utc), _utc(self.end_utc)


class ObservationsQuery(WeekWindow):
    modality: Modality


class SignalWindowQuery(_Strict):
    """I-1 input: the only arguments the LLM supplies. Patient and week are injected by code."""

    modality: Modality
    start_utc: AwareDatetime = Field(description="ISO 8601 UTC, e.g. 2026-03-02T10:00:00Z")
    end_utc: AwareDatetime = Field(description="ISO 8601 UTC; at most 2 hours after start_utc")


# ---- outputs ------------------------------------------------------------------------------------


class PatientProfile(_Strict):
    """D-1 output. Generator parameters (baseline_rhr_bpm, ...) are deliberately absent (FR-6)."""

    patient_id: str
    age_band: str
    sex: Literal["F", "M"]
    has_medications: bool


class DailySummaryList(_Strict):
    items: list[DailySummary]


class CoverageReport(_Strict):
    coverage: list[Coverage]
    wear_periods: list[WearPeriod]


class SleepSessionList(_Strict):
    items: list[SleepSession]


class MedicationRecord(_Strict):
    medications: list[Medication]
    doses: list[DoseEvent]


class ObservationSeries(_Strict):
    modality: Modality
    items: list[Observation]


class SignalWindowSummary(_Strict):
    tool_call_id: str
    source_ref: str | None = Field(description="Loader tool call the data came from")
    modality: Modality
    unit: str
    n: int
    mean: float | None
    min: float | None
    max: float | None
    coverage_pct: float
    artifact_minutes: int
