"""Shared wording helpers: how times, days and windows are written in report text.
The guardrail parses the same formats, so narrative text stays checkable."""

from __future__ import annotations

from datetime import date, datetime, time, timedelta

WEEKDAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August",
          "September", "October", "November", "December"]


def iso(dt: datetime) -> str:
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_iso(s: str) -> datetime:
    return datetime.fromisoformat(s.replace("Z", "+00:00"))


def day_words(d: date) -> str:
    """'Mon 2 Mar'."""
    return f"{WEEKDAYS[d.weekday()][:3]} {d.day} {MONTHS[d.month - 1][:3]}"


def hhmm(dt: datetime) -> str:
    return dt.strftime("%H:%M")


def window_words(start: datetime, end: datetime) -> str:
    """'Mon 2 Mar 10:00–10:40 UTC', 'all of Thu 5 Mar', 'Tue 3 Mar 08:00 – Wed 4 Mar 06:00 UTC'."""
    if start.time() == time() and end - start == timedelta(days=1):
        return f"all of {day_words(start.date())}"
    last = end - timedelta(minutes=1) if end > start else end
    if start.date() == last.date():
        end_s = "24:00" if end.time() == time() and end.date() != start.date() else hhmm(end)
        return f"{day_words(start.date())} {hhmm(start)}–{end_s} UTC"
    return f"{day_words(start.date())} {hhmm(start)} – {day_words(end.date())} {hhmm(end)} UTC"


def join_words(items: list[str]) -> str:
    if len(items) <= 1:
        return "".join(items)
    return ", ".join(items[:-1]) + " and " + items[-1]


def fmt_num(x) -> str:
    """Numbers exactly as stored (no re-rounding), so text matches the evidence values."""
    if isinstance(x, float) and x.is_integer():
        return str(int(x))
    return str(x)
