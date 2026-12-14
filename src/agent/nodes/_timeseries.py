"""Small deterministic helpers shared by nodes (pure functions, unit-tested)."""

from __future__ import annotations

from collections.abc import Iterable
from datetime import UTC, date, datetime, time, timedelta

MINUTE = timedelta(minutes=1)


def window_days(start: datetime, end: datetime) -> list[tuple[date, datetime, datetime]]:
    """UTC calendar days touched by [start, end), each clipped to the window."""
    out = []
    day = datetime.combine(start.astimezone(UTC).date(), time(), UTC)
    while day < end:
        out.append((day.date(), max(day, start), min(day + timedelta(days=1), end)))
        day += timedelta(days=1)
    return out


def minutes_between(start: datetime, end: datetime) -> int:
    return int((end - start) / MINUTE)


def runs(minutes: Iterable[datetime], max_gap_minutes: int = 0
         ) -> list[tuple[datetime, datetime, int]]:
    """Group sorted minute timestamps into runs. Consecutive minutes always join; with
    ``max_gap_minutes`` > 0, a run also bridges up to that many missing minutes (short dips below
    a threshold, review finding C1). Returns (first_minute, end_exclusive, span_minutes); a run
    starts and ends on a present minute."""
    out: list[tuple[datetime, datetime, int]] = []
    start = prev = None
    step = MINUTE * (1 + max_gap_minutes)
    for ts in minutes:
        if prev is None or ts - prev > step:
            if start is not None:
                out.append((start, prev + MINUTE, minutes_between(start, prev + MINUTE)))
            start = ts
        prev = ts
    if start is not None:
        out.append((start, prev + MINUTE, minutes_between(start, prev + MINUTE)))
    return out


def missing_runs(present: set[datetime], start: datetime, end: datetime):
    """Runs of minutes in [start, end) with no sample."""
    absent = (start + i * MINUTE for i in range(minutes_between(start, end)))
    return runs(t for t in absent if t not in present)


def fmt_day(d: date) -> str:
    return d.strftime("%a %-d %b")  # e.g. "Tue 3 Mar"


def fmt_window(start: datetime, end: datetime) -> str:
    """Human wording for a UTC window, used in impact texts."""
    if start.time() == time() and end - start == timedelta(days=1):
        return f"all of {fmt_day(start.date())}"
    last = end - MINUTE
    if start.date() == last.date():
        end_s = "24:00" if end.time() == time() else f"{end:%H:%M}"
        return f"{fmt_day(start.date())} {start:%H:%M}–{end_s} UTC"
    return f"{fmt_day(start.date())} {start:%H:%M} – {fmt_day(last.date())} {end:%H:%M} UTC"
