"""Node 4, detect_anomalies (design §2.5 #4, §2.7). Deterministic hard rules (R5, ADR 0008).

The LLM never adds, removes or re-ranks what this node decides. Every anomaly carries its rule id,
the thresholds used and evidence pointing to tool calls (FR-8). Events that look unusual but the
rules do not flag (e.g. high heart rate during exercise) become NotableEvents with the reason
(explainability, alert fatigue). Thresholds: ``agent.toml`` [rules.detection].
"""

from __future__ import annotations

from datetime import datetime, time, timedelta

from agent.graph import RunContext
from agent.state import AgentState, Anomaly, Evidence, NotableEvent

SEVERITY_RANK = {"info": 0, "review": 1, "urgent-review": 2}
DOMAIN_OF = {
    "HIGH_HR_AT_REST": "heart_rate", "LOW_HR_EPISODE": "heart_rate",
    "ELEVATED_RESTING_HR": "heart_rate", "POOR_SLEEP_STREAK": "sleep",
    "MISSED_MEDICATION": "medication", "LOW_ACTIVITY_DAY": "activity",
    "STRESS_EPISODE": "stress_eda",
}


def _n(x) -> str:
    return str(int(x)) if isinstance(x, float) and x.is_integer() else str(x)


def _dt(s: str) -> datetime:
    return datetime.fromisoformat(s)


def _confidence(coverage_pct: float | None, min_pct: float) -> str:
    if coverage_pct is None:
        return "low"
    return "high" if coverage_pct >= min_pct else "medium"


def detect(state: AgentState, ctx: RunContext) -> tuple[list[dict], list[dict]]:
    rules, det = ctx.rules, ctx.rules.detection
    dr = state.domain_results
    found: list[dict] = []
    notable: list[dict] = []
    tz = state.config.window_start.tzinfo

    # ---- heart rate runs: R-HR-REST-01, R-HR-LOW-01 (+ notable exercise) ----
    hr = dr.get("heart_rate")
    if hr and hr.status != "insufficient_data":
        for e in hr.events:
            cov = 100 * e["n_samples"] / e["duration_min"]
            steps = e["steps_per_min_mean"]
            refs = e["evidence_refs"]
            past = e.get("minutes_past_threshold", e["n_samples"])
            side = (f"at or above {_n(rules.cardio.high_hr_bpm)}" if e["kind"] == "hr_high_run"
                    else f"below {_n(rules.cardio.low_hr_bpm)}")
            dips = (f" {past} of {e['n_samples']} minutes {side} bpm; dips of at most "
                    f"{e['max_dip_minutes']} minutes are bridged." if past < e["n_samples"] else "")
            hr_ev = Evidence(tool_call_id=refs[0], statement=(
                f"{e['n_samples']} one-minute heart-rate samples, mean {_n(e['hr_mean'])} bpm, "
                + (f"max {_n(e['hr_max'])} bpm." if "hr_max" in e
                   else f"min {_n(e['hr_min'])} bpm.") + dips),
                values={"n_samples": e["n_samples"], "hr_mean_bpm": e["hr_mean"],
                        **({"hr_max_bpm": e["hr_max"]} if "hr_max" in e
                           else {"hr_min_bpm": e["hr_min"]}),
                        "duration_min": e["duration_min"], "minutes_past_threshold": past,
                        "max_dip_minutes": e.get("max_dip_minutes", 0)})
            if e["kind"] == "hr_low_run":
                found.append(dict(
                    type="LOW_HR_EPISODE", severity="review", start=e["start_utc"],
                    end=e["end_utc"], rule_id="R-HR-LOW-01",
                    description=(f"Heart rate below {rules.cardio.low_hr_bpm:g} bpm for "
                                 f"{e['duration_min']} minutes."),
                    confidence=_confidence(cov, det.min_window_coverage_pct),
                    evidence=[hr_ev, Evidence(tool_call_id=refs[0],
                              statement=f"Threshold: below {rules.cardio.low_hr_bpm:g} bpm for "
                                        f"at least {rules.cardio.min_run_minutes} minutes.",
                              values={"threshold_bpm": rules.cardio.low_hr_bpm,
                                      "min_minutes": rules.cardio.min_run_minutes})],
                    caveat=None))
                continue
            steps_ref = refs[1] if len(refs) > 1 else refs[0]
            if steps is not None and steps <= det.rest_max_steps_per_min:
                found.append(dict(
                    type="HIGH_HR_AT_REST", severity="urgent-review", start=e["start_utc"],
                    end=e["end_utc"], rule_id="R-HR-REST-01",
                    description=(f"Heart rate at or above {rules.cardio.high_hr_bpm:g} bpm for "
                                 f"{e['duration_min']} minutes while at rest."),
                    confidence=_confidence(min(cov, e["steps_coverage_pct"]),
                                           det.min_window_coverage_pct),
                    evidence=[hr_ev, Evidence(
                        tool_call_id=steps_ref,
                        statement=f"Mean {steps} steps per minute in the same minutes.",
                        values={"steps_per_min_mean": steps,
                                "rest_max_steps_per_min": det.rest_max_steps_per_min}),
                        *([Evidence(tool_call_id=refs[0],
                                    statement=f"Personal resting heart rate this week: "
                                              f"{_n(hr.baselines['resting_hr_median'])} bpm.",
                                    values={"resting_hr_median_bpm":
                                            hr.baselines["resting_hr_median"]})]
                          if "resting_hr_median" in hr.baselines else [])],
                    caveat=None))
            elif steps is None:
                found.append(dict(
                    type="HIGH_HR_AT_REST", severity="urgent-review", start=e["start_utc"],
                    end=e["end_utc"], rule_id="R-HR-REST-01",
                    description=(f"Heart rate at or above {rules.cardio.high_hr_bpm:g} bpm for "
                                 f"{e['duration_min']} minutes; activity unknown."),
                    confidence="low", evidence=[hr_ev],
                    caveat="No step data in this window, so exercise cannot be ruled out."))
            else:
                why = ("consistent with exercise"
                       if steps >= det.exercise_min_steps_per_min else "during moderate activity")
                notable.append(dict(
                    domain="heart_rate", start=e["start_utc"], end=e["end_utc"],
                    why=(f"Heart rate about {round(e['hr_mean'])} bpm with a mean of {steps} "
                         f"steps per minute ({why}); not flagged."),
                    evidence=[hr_ev, Evidence(tool_call_id=steps_ref,
                                              statement=f"Mean {steps} steps per minute.",
                                              values={"steps_per_min_mean": steps})]))

    # ---- R-RHR-01: elevated resting heart rate (consecutive days merged) ----
    if hr and hr.status != "insufficient_data" and "resting_hr_median" in hr.baselines:
        base = hr.baselines["resting_hr_median"]
        days = sorted(d for d, f in hr.daily_features.items()
                      if f["resting_hr"] is not None
                      and f["resting_hr"] >= base + det.elevated_rhr_delta_bpm)
        groups: list[list[str]] = []
        for d in days:
            if groups and (datetime.fromisoformat(d) - datetime.fromisoformat(groups[-1][-1])
                           == timedelta(days=1)):
                groups[-1].append(d)
            else:
                groups.append([d])
        for g in groups:
            vals = {d: hr.daily_features[d]["resting_hr"] for d in g}
            start = datetime.combine(datetime.fromisoformat(g[0]).date(), time(), tz)
            end = datetime.combine(datetime.fromisoformat(g[-1]).date(), time(), tz) \
                + timedelta(hours=rules.cardio.night_end_hour)
            found.append(dict(
                type="ELEVATED_RESTING_HR", severity="review", start=start.isoformat(),
                end=end.isoformat(), rule_id="R-RHR-01",
                description=(f"Resting heart rate at least {det.elevated_rhr_delta_bpm:g} bpm "
                             f"above the personal baseline on {len(g)} day(s)."),
                confidence="high",
                evidence=[Evidence(tool_call_id=hr.metrics[0].evidence_ref,
                                   statement=(f"Resting heart rate {', '.join(f'{v} bpm ({d})' for d, v in vals.items())}; "  # noqa: E501
                                              f"personal baseline {base} bpm."),
                                   values={**{f"resting_hr_{d}": v for d, v in vals.items()},
                                           "baseline_bpm": base,
                                           "delta_threshold_bpm": det.elevated_rhr_delta_bpm})],
                caveat=None))

    # ---- R-SLEEP-01: streak of short nights ----
    sl = dr.get("sleep")
    if sl and sl.status != "insufficient_data":
        nights = sorted(sl.events, key=lambda e: e["start_utc"])
        streak: list[dict] = []
        for n in [*nights, None]:
            if n is not None and n["asleep_h"] < det.short_night_hours:
                streak.append(n)
                continue
            if len(streak) >= det.min_short_night_streak:
                found.append(dict(
                    type="POOR_SLEEP_STREAK", severity="review", start=streak[0]["start_utc"],
                    end=streak[-1]["end_utc"], rule_id="R-SLEEP-01",
                    description=(f"{len(streak)} consecutive nights with less than "
                                 f"{det.short_night_hours:g} hours asleep."),
                    confidence="high",
                    evidence=[Evidence(tool_call_id=streak[0]["evidence_refs"][0], statement=(
                        "Hours asleep: " + ", ".join(f"{x['asleep_h']} h (night of "
                                                      f"{x['night_of']})" for x in streak) + "."),
                        values={**{f"asleep_h_{x['night_of']}": x["asleep_h"] for x in streak},
                                "threshold_h": det.short_night_hours,
                                "nights": len(streak)})],
                    caveat=None))
            streak = []

    # ---- R-MED-01: consecutive missed doses ----
    med = dr.get("medication")
    if med and med.status not in ("insufficient_data", "not_available"):
        adherence = next((m for m in med.metrics if m.name == "medication_adherence"), None)
        for e in med.events:
            if e["kind"] == "missed_dose_run" and e["count"] >= det.min_missed_dose_streak:
                found.append(dict(
                    type="MISSED_MEDICATION", severity="review", start=e["start_utc"],
                    end=e["end_utc"], rule_id="R-MED-01",
                    description=f"{e['count']} consecutive scheduled doses with no intake record.",
                    confidence="high",
                    evidence=[Evidence(tool_call_id=e["evidence_refs"][0], statement=(
                        f"{e['count']} doses scheduled "
                        + ", ".join(_dt(s).strftime("%Y-%m-%d %H:%M") for s in e["scheduled"])
                        + " UTC have no taken time"
                        + (f"; adherence this week {adherence.value}% ({adherence.scope})."
                           if adherence else ".")),
                        values={"doses_missed": e["count"],
                                "adherence_pct": adherence.value if adherence else None})],
                    caveat="Absence of an intake record may mean a logging gap rather than a "
                           "missed dose."))
            elif e["kind"] == "late_dose":
                notable.append(dict(
                    domain="medication", start=e["start_utc"], end=e["end_utc"],
                    why=f"Dose taken {e['delay_min']} minutes after schedule; not flagged.",
                    evidence=[Evidence(tool_call_id=e["evidence_refs"][0],
                                       statement=f"Taken {e['delay_min']} minutes late.",
                                       values={"delay_min": e["delay_min"]})]))

    # ---- R-ACT-01: low-activity day ----
    act = dr.get("activity")
    if act and act.status != "insufficient_data" and "steps_daily_median" in act.baselines:
        med_steps = act.baselines["steps_daily_median"]
        for d, f in sorted(act.daily_features.items()):
            if (f["steps_total"] is not None
                    and f["steps_coverage_pct"] >= rules.data_quality.good_day_coverage_pct
                    and f["steps_total"] < med_steps * det.low_activity_pct_of_median / 100):
                start = datetime.combine(datetime.fromisoformat(d).date(), time(), tz)
                found.append(dict(
                    type="LOW_ACTIVITY_DAY", severity="info", start=start.isoformat(),
                    end=(start + timedelta(days=1)).isoformat(), rule_id="R-ACT-01",
                    description=(f"Steps below {det.low_activity_pct_of_median:g}% of the "
                                 f"personal median."),
                    confidence="high",
                    evidence=[Evidence(tool_call_id=act.metrics[0].evidence_ref, statement=(
                        f"{f['steps_total']} steps on {d}; personal median {round(med_steps)} "
                        f"steps/day."), values={"steps_total": f["steps_total"],
                                                 "median_steps": round(med_steps),
                                                 "coverage_pct": f["steps_coverage_pct"]})],
                    caveat=None))

    # ---- R-STRESS-01: EDA rise + raised heart rate at rest ----
    eda = dr.get("stress_eda")
    if (eda and eda.status != "insufficient_data" and hr
            and "resting_hr_median" in hr.baselines):
        hr_base = hr.baselines["resting_hr_median"]
        for e in eda.events:
            if (e["hr_mean"] is not None and e["steps_per_min_mean"] is not None
                    and e["hr_mean"] >= hr_base + det.stress_hr_above_baseline_bpm
                    and e["steps_per_min_mean"] <= det.rest_max_steps_per_min):
                found.append(dict(
                    type="STRESS_EPISODE", severity="review", start=e["start_utc"],
                    end=e["end_utc"], rule_id="R-STRESS-01",
                    description=(f"EDA at least {rules.physiology.eda_rise_us:g} uS above the "
                                 f"personal baseline for {e['duration_min']} minutes with raised "
                                 f"heart rate at rest."),
                    confidence="high",
                    evidence=[Evidence(tool_call_id=e["evidence_refs"][0], statement=(
                        f"EDA mean {e['eda_mean']} uS (baseline {eda.baselines['eda_median']} uS),"
                        f" heart rate mean {e['hr_mean']} bpm, {e['steps_per_min_mean']} steps "
                        f"per minute."), values={"eda_mean_us": e["eda_mean"],
                                                "eda_baseline_us": eda.baselines["eda_median"],
                                                "hr_mean_bpm": e["hr_mean"],
                                                "steps_per_min_mean": e["steps_per_min_mean"]})],
                    caveat=None))
    return found, notable


def detect_anomalies(state: AgentState, ctx: RunContext) -> dict:
    found, notable = detect(state, ctx)
    found.sort(key=lambda a: (a["start"], a["type"]))
    dq_issues = state.data_quality.issues
    anomalies = []
    for i, a in enumerate(found, 1):
        caveat = a["caveat"]
        for issue in dq_issues:  # lower confidence if a data problem overlaps
            if (issue.start_utc < _dt(a["end"]) and _dt(a["start"]) < issue.end_utc
                    and a["confidence"] == "high"):
                a["confidence"] = "medium"
                caveat = (caveat + " " if caveat else "") + f"Overlaps {issue.issue_id}."
        anomalies.append(Anomaly(
            anomaly_id=f"A{i}", type=a["type"], severity=a["severity"],
            start_utc=_dt(a["start"]), end_utc=_dt(a["end"]), description=a["description"],
            rule_id=a["rule_id"], confidence=a["confidence"], evidence=a["evidence"],
            data_quality_caveat=caveat))
    notable_events = [NotableEvent(event_id=f"N{i}", domain=n["domain"],
                                   start_utc=_dt(n["start"]), end_utc=_dt(n["end"]),
                                   why_not_flagged=n["why"], evidence=n["evidence"])
                      for i, n in enumerate(sorted(notable, key=lambda n: n["start"]), 1)]
    top = max((SEVERITY_RANK[a.severity] for a in anomalies), default=0)
    attention = {0: "routine", 1: "review", 2: "urgent-review"}[top]
    return {"anomalies": anomalies, "notable_events": notable_events,
            "attention_level": attention}
