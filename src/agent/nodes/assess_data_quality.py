"""Node 2, assess_data_quality (design §2.5 #2; the suggested "validate_and_clean").

Deterministic, no LLM. MEASURES data quality and NEVER alters the data: imputing or dropping
values would hide gaps the clinician must see (R3). Thresholds come from ``agent.toml`` [rules].

Produces:
- coverage per day and modality (% of expected one-minute samples);
- DATA_GAP issues: a device recorded nothing for >= ``min_gap_minutes`` (rule R-DQ-GAP-01), or a
  stream could not be loaded at all;
- LOW_COVERAGE issues: a day below ``good_day_coverage_pct`` that no gap explains;
- DATA_QUALITY_ISSUE: >= ``min_artifact_minutes`` consecutive artifact samples (R-DQ-ART-01);
- usable_domains / unusable_reasons for the analyzers (core = heart rate, activity, sleep).
Normal short charging gaps (< 2 h) are deliberately not reported.
"""

from __future__ import annotations

from datetime import datetime, time, timedelta

from agent.graph import RunContext
from agent.nodes._timeseries import (
    fmt_day,
    fmt_window,
    minutes_between,
    missing_runs,
    runs,
    window_days,
)
from agent.state import AgentState, DataQualityIssue, DataQualityReport

DEVICE_MODALITIES = {"fitbit": ("heart_rate", "steps"), "empatica": ("eda", "skin_temp")}
DOMAIN_MODALITY = {"heart_rate": "heart_rate", "activity": "steps", "stress_eda": "eda",
                   "skin_temp": "skin_temp"}
MODALITY_LABEL = {"heart_rate": "heart rate", "steps": "steps", "eda": "EDA",
                  "skin_temp": "skin temperature"}


def _label(mods) -> str:
    return " and ".join(MODALITY_LABEL[m] for m in mods)


def _cap(m: str) -> str:
    """Sentence-case a modality label without lower-casing acronyms (EDA)."""
    label = MODALITY_LABEL[m]
    return label[0].upper() + label[1:]


def _gap_impact(mods: list[str], start: datetime, end: datetime, rules) -> str:
    parts = [f"No {_label(mods)} data {fmt_window(start, end)}: events in this window "
             f"cannot be detected"]
    night_start, night_end = rules.cardio.night_start_hour, rules.cardio.night_end_hour
    if "heart_rate" in mods:
        day = start.date()
        while datetime.combine(day, time(), start.tzinfo) < end:
            ns = datetime.combine(day, time(night_start), start.tzinfo)
            ne = datetime.combine(day, time(), start.tzinfo) + timedelta(hours=night_end)
            overlap = (min(end, ne) - max(start, ns)).total_seconds() / 60
            span = (ne - ns).total_seconds() / 60
            if overlap > span * (1 - rules.cardio.min_night_coverage_pct / 100):
                parts.append(f"resting heart rate for {fmt_day(day)} cannot be computed")
            day += timedelta(days=1)
    if "steps" in mods:
        parts.append("step totals for the affected day(s) are undercounts")
    return "; ".join(parts) + "."


def assess_data_quality(state: AgentState, ctx: RunContext) -> dict:
    cfg, week, rules = state.config, state.week, ctx.rules.data_quality
    start, end = cfg.window_start, cfg.window_end
    days = window_days(start, end)
    loaded = {m for m in week.observations if m in week.source_calls}
    present = {m: {o.timestamp_utc for o in rows} for m, rows in week.observations.items()}

    # coverage per day and modality, computed from the samples themselves
    coverage: dict[str, dict[str, float]] = {}
    for day, ds, de in days:
        minutes = minutes_between(ds, de)
        coverage[day.isoformat()] = {
            m: round(100 * sum(1 for t in present.get(m, ()) if ds <= t < de) / minutes, 1)
            for m in ("heart_rate", "steps", "eda", "skin_temp")
        }

    issues: list[dict] = []

    def refs(*streams):
        return [week.source_calls[s] for s in streams if s in week.source_calls]

    # streams that could not be loaded at all
    for device, mods in DEVICE_MODALITIES.items():
        for m in mods:
            if m not in loaded:
                issues.append(dict(type="DATA_GAP", device=device, modalities=[m],
                                   start_utc=start, end_utc=end, coverage_pct=None,
                                   impact=f"{_cap(m)} could not be "
                                          f"loaded (tool error): that domain cannot be analysed.",
                                   evidence_refs=refs("coverage")))

    # device gaps: no sample in ANY of the device's loaded modalities for >= min_gap_minutes
    for device, mods in DEVICE_MODALITIES.items():
        dev_mods = [m for m in mods if m in loaded]
        if not dev_mods:
            continue
        worn = set().union(*(present[m] for m in dev_mods))
        for gs, ge, n in missing_runs(worn, start, end):
            if n < rules.min_gap_minutes:
                continue
            touched = [d.isoformat() for d, ds, de in days if ds < ge and gs < de]
            cov = min(coverage[d][dev_mods[0]] for d in touched)
            issues.append(dict(type="DATA_GAP", device=device, modalities=dev_mods,
                               start_utc=gs, end_utc=ge, coverage_pct=cov,
                               impact=_gap_impact(dev_mods, gs, ge, ctx.rules),
                               evidence_refs=refs("coverage", *dev_mods)))

    # days below the coverage threshold that no gap explains
    for device, mods in DEVICE_MODALITIES.items():
        for m in mods:
            if m not in loaded:
                continue
            for day, ds, de in days:
                pct = coverage[day.isoformat()][m]
                explained = any(i["type"] == "DATA_GAP" and m in i["modalities"]
                                and i["start_utc"] < de and ds < i["end_utc"] for i in issues)
                if pct < rules.good_day_coverage_pct and not explained:
                    issues.append(dict(type="LOW_COVERAGE", device=device, modalities=[m],
                                       start_utc=ds, end_utc=de, coverage_pct=pct,
                                       impact=f"{_cap(m)} coverage on "
                                              f"{fmt_day(day)} is {pct}%: that day's values "
                                              f"are less reliable.",
                                       evidence_refs=refs("coverage", m)))

    # artifact runs (samples present but flagged by the device)
    for device, mods in DEVICE_MODALITIES.items():
        for m in mods:
            flagged = sorted(o.timestamp_utc for o in week.observations.get(m, [])
                             if o.quality == "artifact")
            for rs, re_, n in runs(flagged):
                if n >= rules.min_artifact_minutes:
                    issues.append(dict(type="DATA_QUALITY_ISSUE", device=device, modalities=[m],
                                       start_utc=rs, end_utc=re_, coverage_pct=None,
                                       impact=f"{_cap(m)} readings "
                                              f"{fmt_window(rs, re_)} are marked as artifacts "
                                              f"and are excluded from analysis.",
                                       evidence_refs=refs(m)))

    issues.sort(key=lambda i: (i["start_utc"], i["device"], i["type"]))
    dq_issues = [DataQualityIssue(issue_id=f"DQ{k}", **i) for k, i in enumerate(issues, 1)]

    # which domains the analyzers may use
    usable, reasons = set(), {}
    for domain, m in DOMAIN_MODALITY.items():
        good = sum(coverage[d.isoformat()][m] >= rules.good_day_coverage_pct for d, _, _ in days)
        if m not in loaded:
            reasons[domain] = f"{MODALITY_LABEL[m]} stream could not be loaded"
        elif good < min(rules.usable_min_good_days, len(days)):
            reasons[domain] = (f"only {good} of {len(days)} days with >= "
                               f"{rules.good_day_coverage_pct:g}% {MODALITY_LABEL[m]} coverage")
        else:
            usable.add(domain)
    if "sleep" not in week.source_calls:
        reasons["sleep"] = "sleep stream could not be loaded"
    elif len(week.sleep) < min(rules.usable_min_sleep_nights, len(days)):
        reasons["sleep"] = f"only {len(week.sleep)} sleep sessions recorded"
    else:
        usable.add("sleep")
    if not week.patient.has_medications:
        reasons["medication"] = "not_available: no medication schedule"
    elif "medications" not in week.source_calls:
        reasons["medication"] = "medication stream could not be loaded"
    else:
        usable.add("medication")

    report = DataQualityReport(coverage=coverage, issues=dq_issues, usable_domains=usable,
                               unusable_reasons=reasons)
    return {"data_quality": report}
