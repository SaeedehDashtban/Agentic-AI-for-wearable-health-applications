"""Data tools D-1..D-6 (design §3.4): called by code in ``load_patient_week``, never by the LLM
in prototype 1. Each wraps one read-only sandbox endpoint through ``TechnohealthClient``."""

from __future__ import annotations

from agent.tools.base import Tool, ToolContext
from agent.tools.models import (
    CoverageReport,
    DailySummaryList,
    MedicationRecord,
    ObservationSeries,
    ObservationsQuery,
    PatientProfile,
    PatientRef,
    SleepSessionList,
    WeekWindow,
)


def get_patient_profile(ctx: ToolContext, inp: PatientRef) -> PatientProfile:
    p = ctx.client.patient(inp.patient_id)
    # Keep only the allowed fields: generator parameters are an answer key (FR-6).
    return PatientProfile(
        patient_id=p.patient_id, age_band=p.age_band, sex=p.sex, has_medications=p.has_medications
    )


def get_daily_summary(ctx: ToolContext, inp: WeekWindow) -> DailySummaryList:
    return DailySummaryList(items=ctx.client.daily_summary(inp.patient_id, *inp.as_utc()))


def get_coverage(ctx: ToolContext, inp: WeekWindow) -> CoverageReport:
    coverage, wear = ctx.client.coverage(inp.patient_id, *inp.as_utc())
    return CoverageReport(coverage=coverage, wear_periods=wear)


def get_sleep_sessions(ctx: ToolContext, inp: WeekWindow) -> SleepSessionList:
    return SleepSessionList(items=ctx.client.sleep(inp.patient_id, *inp.as_utc()))


def get_medications(ctx: ToolContext, inp: WeekWindow) -> MedicationRecord:
    meds, doses = ctx.client.medications(inp.patient_id, *inp.as_utc())
    return MedicationRecord(medications=meds, doses=doses)


def get_observations(ctx: ToolContext, inp: ObservationsQuery) -> ObservationSeries:
    start, end = inp.as_utc()
    rows = ctx.client.observations(inp.patient_id, inp.modality, start, end)
    return ObservationSeries(modality=inp.modality, items=rows)


DATA_TOOLS = [
    Tool(
        name="get_patient_profile",
        description=(
            "Return the synthetic patient's age band, sex and whether a medication schedule "
            "exists. Contains no identifiers beyond the synthetic id."
        ),
        input_model=PatientRef,
        output_model=PatientProfile,
        func=get_patient_profile,
        kind="data",
        source="GET /v0/patients/{id}",
    ),
    Tool(
        name="get_daily_summary",
        description=(
            "Per-day aggregates for one patient-week: resting heart rate (mean 00:00-06:00), "
            "total steps, minutes asleep for the night ending that day, heart-rate coverage, "
            "doses scheduled and taken."
        ),
        input_model=WeekWindow,
        output_model=DailySummaryList,
        func=get_daily_summary,
        kind="data",
        source="GET /v0/patients/{id}/daily-summary",
    ),
    Tool(
        name="get_coverage",
        description=(
            "Data completeness: percentage of expected one-minute samples present per day and "
            "modality, plus the periods each device was worn."
        ),
        input_model=WeekWindow,
        output_model=CoverageReport,
        func=get_coverage,
        kind="data",
        source="GET /v0/patients/{id}/coverage",
    ),
    Tool(
        name="get_sleep_sessions",
        description=(
            "Sleep sessions that overlap the window: start, end, minutes asleep and awake, "
            "minutes in deep, light and REM sleep, efficiency."
        ),
        input_model=WeekWindow,
        output_model=SleepSessionList,
        func=get_sleep_sessions,
        kind="data",
        source="GET /v0/patients/{id}/sleep",
    ),
    Tool(
        name="get_medications",
        description=(
            "Medication schedule and dose events in the window. A dose with no taken time means "
            "no intake was recorded, which is not proof that it was missed."
        ),
        input_model=WeekWindow,
        output_model=MedicationRecord,
        func=get_medications,
        kind="data",
        source="GET /v0/patients/{id}/medications",
    ),
    Tool(
        name="get_observations",
        description=(
            "One-minute samples of one signal (heart_rate in bpm, steps per minute, eda in uS, "
            "skin_temp in degC) for the window, each with a quality flag (ok or artifact). "
            "Minutes without data are absent."
        ),
        input_model=ObservationsQuery,
        output_model=ObservationSeries,
        func=get_observations,
        kind="data",
        source="GET /v0/patients/{id}/observations?resolution=1min",
    ),
]
