"""Sandbox data contract v0: a *Technohealth-like* standardized format.

Every field here is a design assumption (docs/architecture/sandbox.md, marked [A]): the real
Technohealth schema is unknown. The models are shared by the generator, the mock API (response
schemas) and the agent's client (tool input/output schemas).
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

CONTRACT_VERSION = "v0"

Vendor = Literal["fitbit", "empatica", "app"]
Modality = Literal["heart_rate", "steps", "eda", "skin_temp"]
Quality = Literal["ok", "artifact"]
Resolution = Literal["1min", "1h", "1d"]

MODALITY_UNITS: dict[str, str] = {
    "heart_rate": "bpm",
    "steps": "count",
    "eda": "uS",
    "skin_temp": "degC",
}
MODALITY_DEVICE: dict[str, str] = {
    "heart_rate": "fitbit",
    "steps": "fitbit",
    "eda": "empatica",
    "skin_temp": "empatica",
}
SUMMED_MODALITIES = {"steps"}  # aggregated by sum; everything else by mean


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Patient(_Model):
    patient_id: str = Field(pattern=r"^SYN-\d{4}$", description="synthetic id, never a real one")
    age_band: str
    sex: Literal["F", "M"]
    baseline_rhr_bpm: int
    chronotype_shift_h: float
    activity_level: float
    has_medications: bool


class Device(_Model):
    device_id: str
    vendor: Vendor
    model: str
    modalities: list[str]


class WearPeriod(_Model):
    device_id: str
    on_utc: datetime
    off_utc: datetime


class Observation(_Model):
    timestamp_utc: datetime
    device_id: str
    modality: Modality
    value: float
    unit: str
    quality: Quality = "ok"


class AggregatedObservation(_Model):
    """One bucket at 1h/1d resolution. ``value`` is a mean (sum for steps)."""

    bucket_start_utc: datetime
    modality: Modality
    value: float | None
    unit: str
    n_samples: int
    coverage_pct: float


class SleepSession(_Model):
    night_of: date  # date of the evening the night starts (bedtime may fall after midnight)
    start_utc: datetime
    end_utc: datetime
    minutes_asleep: int
    minutes_awake: int
    deep_min: int
    light_min: int
    rem_min: int
    efficiency_pct: float


class Medication(_Model):
    med_id: str
    name: str  # generic placeholder, not a real drug
    schedule: list[str]  # "HH:MM" UTC


class DoseEvent(_Model):
    med_id: str
    scheduled_utc: datetime
    taken_utc: datetime | None  # None = missed


class Coverage(_Model):
    day: date
    modality: Modality
    coverage_pct: float


class DailySummary(_Model):
    day: date
    resting_hr_bpm: float | None  # mean HR 00:00-06:00
    steps_total: int | None
    sleep_minutes: int | None  # session that ended on this day
    hr_coverage_pct: float
    doses_scheduled: int
    doses_taken: int


class Label(_Model):
    """Ground truth for one injected event or decoy. Never served by the API."""

    label_id: str
    type: str
    is_decoy: bool
    start_utc: datetime
    end_utc: datetime
    modalities: list[str]
    params: dict
    expected_flag: str | None  # None for decoys: must NOT be flagged
    severity: Literal["info", "review", "urgent-review"] | None = None


class Manifest(_Model):
    contract_version: str = CONTRACT_VERSION
    generator_version: str
    cohort: str
    config_sha256: str
    start_utc: datetime
    days: int
    history_weeks: int = 0  # prior weeks before start_utc (labels in history_labels.json)
    patients: list[str]
