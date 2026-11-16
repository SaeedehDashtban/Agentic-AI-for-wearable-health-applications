"""Synthetic one-week heart-rate generator. No real patient data, ever.

Produces 5-minute samples for 7 days (2,016 rows) with a simple day/night rhythm, a short daily
walk, Gaussian noise, and optional injected events (high-HR episode, low-HR episode, non-wear gap).
The values are made up to exercise the pipeline; they are not physiologically validated.
"""

from __future__ import annotations

import random
from dataclasses import dataclass
from datetime import datetime, timedelta

SAMPLE_MINUTES = 5
SAMPLES_PER_DAY = 24 * 60 // SAMPLE_MINUTES  # 288
DEFAULT_START = datetime(2026, 3, 2)  # a Monday


@dataclass(frozen=True)
class Event:
    kind: str  # "high_hr" | "low_hr" | "gap"
    day: int  # 0 = Monday ... 6 = Sunday
    start_hour: float
    duration_min: int
    bpm: int | None = None


@dataclass(frozen=True)
class WeekSpec:
    seed: int
    resting_hr: int = 62
    events: tuple[Event, ...] = ()
    start: datetime = DEFAULT_START


def spec_from_dict(d: dict) -> WeekSpec:
    events = tuple(Event(**e) for e in d.get("events", []))
    return WeekSpec(seed=d["seed"], resting_hr=d.get("resting_hr", 62), events=events)


def _baseline(minute_of_day: int, rest: int) -> float:
    hour = minute_of_day / 60
    if hour < 6:
        return rest
    if hour < 7:
        return rest + 15 * (hour - 6)
    if hour < 23:
        return rest + 15
    return rest + 5


def generate_week(spec: WeekSpec) -> list[dict]:
    """Return rows ``{"timestamp": "YYYY-MM-DDTHH:MM", "bpm": int | None}``."""
    rng = random.Random(spec.seed)
    walk_start = {d: rng.randint(17 * 12, 18 * 12) for d in range(7)}  # 17:00-18:00
    values: list[list[float | None]] = []
    for day in range(7):
        day_values: list[float | None] = []
        for i in range(SAMPLES_PER_DAY):
            bpm = _baseline(i * SAMPLE_MINUTES, spec.resting_hr) + rng.gauss(0, 2.5)
            if walk_start[day] <= i < walk_start[day] + 6:  # 30-minute walk
                bpm += 35 + rng.uniform(0, 5)
            day_values.append(bpm)
        values.append(day_values)

    for ev in spec.events:
        first = int(ev.start_hour * 60) // SAMPLE_MINUTES
        for k in range(ev.duration_min // SAMPLE_MINUTES):
            day, idx = divmod(ev.day * SAMPLES_PER_DAY + first + k, SAMPLES_PER_DAY)
            if day > 6:
                break
            if ev.kind == "gap":
                values[day][idx] = None
            elif ev.kind == "high_hr":
                values[day][idx] = ev.bpm + rng.uniform(-3, 3)
            elif ev.kind == "low_hr":
                values[day][idx] = ev.bpm + rng.uniform(-1.5, 1.5)
            else:
                raise ValueError(f"unknown event kind: {ev.kind}")

    rows = []
    for day in range(7):
        for i in range(SAMPLES_PER_DAY):
            ts = spec.start + timedelta(days=day, minutes=i * SAMPLE_MINUTES)
            v = values[day][i]
            rows.append({"timestamp": ts.strftime("%Y-%m-%dT%H:%M"),
                         "bpm": None if v is None else round(v)})
    return rows


def to_csv(rows: list[dict]) -> str:
    lines = ["timestamp,bpm"]
    lines += [f"{r['timestamp']},{'' if r['bpm'] is None else r['bpm']}" for r in rows]
    return "\n".join(lines)


def from_csv(text: str) -> list[dict]:
    rows = []
    for line in text.strip().splitlines()[1:]:
        ts, _, bpm = line.partition(",")
        rows.append({"timestamp": ts.strip(), "bpm": int(bpm) if bpm.strip() else None})
    return rows
