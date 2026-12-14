"""Investigation tool I-1 (design §3.5): the only tool the LLM sees in prototype 1.

Served from the week already loaded in memory (``WeekCache``), so it cannot reach another patient
or time window and makes no API call. The patient and week are never LLM arguments.
"""

from __future__ import annotations

from statistics import mean

from agent.tools.base import Tool, ToolContext
from agent.tools.models import (
    MAX_SIGNAL_WINDOW,
    SignalWindowQuery,
    SignalWindowSummary,
    ToolError,
    ToolErrorCode,
)
from sandbox.models import MODALITY_UNITS


def get_signal_window(ctx: ToolContext, inp: SignalWindowQuery) -> SignalWindowSummary:
    week = ctx.week
    if week is None:
        raise ToolError(ToolErrorCode.NO_DATA, "no patient-week loaded for investigation")
    start, end = inp.start_utc, inp.end_utc
    if end <= start:
        raise ToolError(ToolErrorCode.OUT_OF_SCOPE, "end_utc must be after start_utc")
    if end - start > MAX_SIGNAL_WINDOW:
        raise ToolError(ToolErrorCode.OUT_OF_SCOPE, "window must be at most 2 hours")
    if start < week.start_utc or end > week.end_utc:
        raise ToolError(
            ToolErrorCode.OUT_OF_SCOPE,
            f"window must be inside {week.start_utc.isoformat()} .. {week.end_utc.isoformat()}",
        )
    rows = [o for o in week.observations.get(inp.modality, []) if start <= o.timestamp_utc < end]
    values = [o.value for o in rows]
    minutes = (end - start).total_seconds() / 60
    return SignalWindowSummary(
        tool_call_id=ctx.call_id,
        source_ref=week.source_refs.get(inp.modality),
        modality=inp.modality,
        unit=MODALITY_UNITS[inp.modality],
        n=len(rows),
        mean=round(mean(values), 1) if values else None,
        min=min(values) if values else None,
        max=max(values) if values else None,
        coverage_pct=round(100 * len(rows) / minutes, 1),
        artifact_minutes=sum(o.quality == "artifact" for o in rows),
    )


INVESTIGATION_TOOLS = [
    Tool(
        name="get_signal_window",
        description=(
            "Summarize one signal over a short time window of this patient's week, e.g. to check "
            "heart rate or steps around a flagged event. Returns sample count, mean, min, max and "
            "coverage. Window must be at most 2 hours and inside the allowed range."
        ),
        input_model=SignalWindowQuery,
        output_model=SignalWindowSummary,
        func=get_signal_window,
        kind="investigation",
        source="in-memory week (from get_observations)",
    ),
]
