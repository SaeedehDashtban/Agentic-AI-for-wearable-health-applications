"""Typed access to ``rules.json``: every threshold the deterministic nodes use lives there."""

from __future__ import annotations

import json
from functools import cache
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

RULES_FILE = Path(__file__).with_name("rules.json")


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class DataQualityRules(_Strict):
    good_day_coverage_pct: float = Field(gt=0, le=100)
    min_gap_minutes: int = Field(gt=0)
    min_artifact_minutes: int = Field(gt=0)
    usable_min_good_days: int = Field(ge=1, le=7)
    usable_min_sleep_nights: int = Field(ge=1, le=7)


class CardioRules(_Strict):
    # "asleep_in_night_window": samples inside BOTH a sleep session and the night window
    # (default; avoids counting awake minutes after a late bedtime). "night_window": the
    # original design §2.5 definition (all samples 00:00-06:00).
    resting_hr_method: Literal["asleep_in_night_window", "night_window"]
    min_resting_minutes: int = Field(gt=0)
    night_start_hour: int = Field(ge=0, le=23)
    night_end_hour: int = Field(ge=1, le=24)
    min_night_coverage_pct: float = Field(gt=0, le=100)
    high_hr_bpm: float = Field(gt=0)
    low_hr_bpm: float = Field(gt=0)
    min_run_minutes: int = Field(gt=0)


class Rules(_Strict):
    note: str = Field(alias="_note")
    data_quality: DataQualityRules
    cardio: CardioRules


@cache
def load_rules(path: str | Path = RULES_FILE) -> Rules:
    return Rules.model_validate(json.loads(Path(path).read_text()))
