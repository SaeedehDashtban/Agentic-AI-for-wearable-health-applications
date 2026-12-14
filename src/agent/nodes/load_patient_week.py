"""Node 1, load_patient_week (design §2.5 #1, M1 task decomposition). Deterministic, no LLM.

Fetches every stream for the patient-week with a FIXED call list through the tool registry (the
node's allowlist is the 6 data tools). Failure behaviour:
- patient profile cannot be loaded (unknown patient, API unreachable, bad key) -> status failed;
- any other stream fails -> recorded in ``errors``, stream left empty; downstream the domain
  becomes ``insufficient_data`` (FR-14). Never a silent partial result.
"""

from __future__ import annotations

from agent.graph import RunContext
from agent.state import AgentState, PatientWeek, RunStatus
from agent.tools import ToolError

NODE = "load_patient_week"
MODALITIES = ("heart_rate", "steps", "eda", "skin_temp")


def load_patient_week(state: AgentState, ctx: RunContext) -> dict:
    cfg, reg = state.config, ctx.registry
    first_record = len(reg.records)
    week_args = {"patient_id": cfg.patient_id, "start_utc": cfg.window_start,
                 "end_utc": cfg.window_end}
    errors = list(state.errors)

    def new_records():
        return [*state.tool_calls, *reg.records[first_record:]]

    try:
        profile_res = reg.call(NODE, "get_patient_profile", {"patient_id": cfg.patient_id})
    except ToolError as err:
        errors.append(f"{NODE}: patient profile unavailable ({err.code.value}): run failed")
        return {"status": RunStatus.FAILED, "tool_calls": new_records(), "errors": errors}
    profile = profile_res.output
    source_calls = {"profile": profile_res.record.id}

    def fetch(stream: str, tool: str, args: dict):
        try:
            res = reg.call(NODE, tool, args)
        except ToolError as err:
            errors.append(f"{NODE}: {stream} not loaded ({err.code.value}); domain will lack data")
            return None
        source_calls[stream] = res.record.id
        return res

    daily = fetch("daily", "get_daily_summary", week_args)
    coverage = fetch("coverage", "get_coverage", week_args)
    sleep = fetch("sleep", "get_sleep_sessions", week_args)
    meds = fetch("medications", "get_medications", week_args) if profile.has_medications else None
    series = {m: fetch(m, "get_observations", {**week_args, "modality": m}) for m in MODALITIES}

    reg.remember_week(cfg.patient_id, cfg.window_start, cfg.window_end,
                      [r for r in series.values() if r is not None])
    week = PatientWeek(
        patient=profile,
        observations={m: list(r.output.items) if r else [] for m, r in series.items()},
        sleep=list(sleep.output.items) if sleep else [],
        medications=list(meds.output.medications) if meds else [],
        doses=list(meds.output.doses) if meds else [],
        coverage=list(coverage.output.coverage) if coverage else [],
        wear_periods=list(coverage.output.wear_periods) if coverage else [],
        daily=list(daily.output.items) if daily else [],
        source_calls=source_calls,
    )
    return {"week": week, "tool_calls": new_records(), "errors": errors}
