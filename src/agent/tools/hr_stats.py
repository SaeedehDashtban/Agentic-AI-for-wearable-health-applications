"""Deterministic heart-rate analysis tools (read-only, no LLM).

Design requirement R1 (docs/literature/state-of-the-art.md): the LLM never computes numbers;
these functions do. Thresholds below are ILLUSTRATIVE tutorial values, not clinical criteria.
"""

from __future__ import annotations

from datetime import datetime
from statistics import mean

HIGH_HR_BPM = 130  # sustained at/above -> HIGH_HR_EPISODE
LOW_HR_BPM = 40  # sustained below -> LOW_HR_EPISODE
MIN_EPISODE_MIN = 30
GOOD_COVERAGE_PCT = 80  # a day below this -> DATA_GAP
SAMPLE_MINUTES = 5
SAMPLES_PER_DAY = 24 * 60 // SAMPLE_MINUTES
WEEKDAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]


def _parse(rows: list[dict]) -> list[tuple[datetime, int | None]]:
    return [(datetime.strptime(r["timestamp"], "%Y-%m-%dT%H:%M"), r["bpm"]) for r in rows]


def _day_key(ts: datetime) -> str:
    return WEEKDAYS[ts.weekday()]


def data_quality(rows: list[dict]) -> dict:
    """Step 1: per-day coverage (% of expected 5-minute samples that have a value)."""
    parsed = _parse(rows)
    days: dict[str, list[int | None]] = {}
    for ts, bpm in parsed:
        days.setdefault(_day_key(ts), []).append(bpm)
    coverage = {
        day: round(100 * sum(v is not None for v in vals) / SAMPLES_PER_DAY)
        for day, vals in days.items()
    }
    return {
        "days": len(coverage),
        "coverage_pct": coverage,
        "days_with_good_coverage": sum(c >= GOOD_COVERAGE_PCT for c in coverage.values()),
        "coverage_threshold_pct": GOOD_COVERAGE_PCT,
    }


def compute_stats(rows: list[dict]) -> dict:
    """Step 2: resting (mean 00:00-06:00), average, max and min heart rate."""
    valid = [(ts, bpm) for ts, bpm in _parse(rows) if bpm is not None]
    if not valid:
        return {"resting_hr": None, "average_hr": None, "max_hr": None, "min_hr": None}
    night = [bpm for ts, bpm in valid if ts.hour < 6]
    max_ts, max_bpm = max(valid, key=lambda x: x[1])
    min_ts, min_bpm = min(valid, key=lambda x: x[1])
    return {
        "resting_hr": round(mean(night)) if night else None,
        "average_hr": round(mean(b for _, b in valid)),
        "max_hr": max_bpm,
        "max_hr_day": _day_key(max_ts),
        "min_hr": min_bpm,
        "min_hr_day": _day_key(min_ts),
    }


def detect_episodes(rows: list[dict]) -> list[dict]:
    """Step 3: sustained high/low runs of consecutive samples (a missing sample breaks a run)."""
    episodes: list[dict] = []
    run: list[tuple[datetime, int]] = []
    run_kind: str | None = None

    def close() -> None:
        if run and len(run) * SAMPLE_MINUTES >= MIN_EPISODE_MIN:
            values = [b for _, b in run]
            ep = {
                "type": run_kind,
                "day": _day_key(run[0][0]),
                "start": run[0][0].strftime("%H:%M"),
                "duration_min": len(run) * SAMPLE_MINUTES,
            }
            if run_kind == "HIGH_HR_EPISODE":
                ep["peak_bpm"] = max(values)
            else:
                ep["lowest_bpm"] = min(values)
            episodes.append(ep)

    for ts, bpm in _parse(rows):
        kind = None
        if bpm is not None and bpm >= HIGH_HR_BPM:
            kind = "HIGH_HR_EPISODE"
        elif bpm is not None and bpm < LOW_HR_BPM:
            kind = "LOW_HR_EPISODE"
        if kind != run_kind:
            close()
            run, run_kind = [], kind
        if kind:
            run.append((ts, bpm))
    close()
    return episodes


def build_facts(rows: list[dict]) -> dict:
    """Combine steps 1-3 into one JSON-serializable fact sheet."""
    quality = data_quality(rows)
    stats = compute_stats(rows)
    flags = detect_episodes(rows)
    for day, pct in quality["coverage_pct"].items():
        if pct < GOOD_COVERAGE_PCT:
            flags.append({"type": "DATA_GAP", "day": day, "coverage_pct": pct})
    flags.sort(key=lambda f: (WEEKDAYS.index(f["day"]), f.get("start", "")))
    return {**stats, **quality, "flags": flags}
