"""Typed access to the ``[rules]`` section of ``agent.toml``: every threshold used by the
deterministic nodes. Change values in the TOML file, never in code."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from agent.config import load_config


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class DataQualityRules(_Strict):
    good_day_coverage_pct: float = Field(gt=0, le=100)
    min_gap_minutes: int = Field(gt=0)
    min_artifact_minutes: int = Field(gt=0)
    usable_min_good_days: int = Field(ge=1, le=7)
    usable_min_sleep_nights: int = Field(ge=1, le=7)


class CardioRules(_Strict):
    # "asleep_in_night_window" (default, ADR 0010) or "night_window" (design §2.5 original)
    resting_hr_method: Literal["asleep_in_night_window", "night_window"]
    min_resting_minutes: int = Field(gt=0)
    night_start_hour: int = Field(ge=0, le=23)
    night_end_hour: int = Field(ge=1, le=24)
    min_night_coverage_pct: float = Field(gt=0, le=100)
    high_hr_bpm: float = Field(gt=0)
    low_hr_bpm: float = Field(gt=0)
    min_run_minutes: int = Field(gt=0)
    max_dip_minutes: int = Field(ge=0, le=5)  # review C1: short dips do not break a run


class ActivityRules(_Strict):
    bout_steps_per_min: float = Field(gt=0)
    bout_min_minutes: int = Field(gt=0)


class PhysiologyRules(_Strict):
    eda_rise_us: float = Field(gt=0)
    min_eda_rise_minutes: int = Field(gt=0)


class DetectionRules(_Strict):
    rest_max_steps_per_min: float = Field(ge=0)
    exercise_min_steps_per_min: float = Field(gt=0)
    min_window_coverage_pct: float = Field(gt=0, le=100)
    elevated_rhr_delta_bpm: float = Field(gt=0)
    short_night_hours: float = Field(gt=0)
    min_short_night_streak: int = Field(ge=1)
    min_missed_dose_streak: int = Field(ge=1)
    low_activity_pct_of_median: float = Field(gt=0, le=100)
    stress_hr_above_baseline_bpm: float = Field(gt=0)


class Rules(_Strict):
    data_quality: DataQualityRules
    cardio: CardioRules
    activity: ActivityRules
    physiology: PhysiologyRules
    detection: DetectionRules


def load_rules(path: str | None = None) -> Rules:
    return Rules.model_validate(load_config(path)["rules"])
