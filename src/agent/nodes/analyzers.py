"""Nodes 3b-3e: activity, sleep, physiology (EDA + skin temperature), medication analyzers
(design §2.5). Deterministic, no LLM. They compute metrics, personal baselines (from this week's
data only, FR-6) and candidate events; ``detect_anomalies`` decides what is flagged.
Any exception -> that domain becomes ``insufficient_data`` + an error; the run continues.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import timedelta
from statistics import mean, median

from agent.graph import RunContext
from agent.nodes._timeseries import minutes_between, runs, window_days
from agent.state import AgentState, DomainResult, Metric


def _r(x, nd=1):
    return None if x is None else round(x, nd)


def _status(state: AgentState, domain: str) -> str:
    dq = state.data_quality
    if domain in dq.usable_domains:
        return "no_findings"
    reason = dq.unusable_reasons.get(domain, "")
    return "not_available" if reason.startswith("not_available") else "insufficient_data"


def _empty(domain: str, status: str) -> DomainResult:
    return DomainResult(domain=domain, status=status, metrics=[], baselines={},
                        daily_features={}, events=[])


def _guard(state: AgentState, node: str, domains: tuple[str, ...],
           compute: Callable[[], dict[str, DomainResult]]) -> dict:
    results = dict(state.domain_results)
    try:
        results.update(compute())
        return {"domain_results": results}
    except Exception as exc:  # design §2.5: domain error -> insufficient_data, run continues
        for d in domains:
            results[d] = _empty(d, "insufficient_data")
        return {"domain_results": results,
                "errors": [*state.errors, f"{node}: {type(exc).__name__}: {exc}"]}


# ---- activity ----------------------------------------------------------------------------------

def compute_activity(state: AgentState, ctx: RunContext) -> DomainResult:
    cfg, week, rules = state.config, state.week, ctx.rules
    ref = week.source_calls.get("steps", "")
    steps = sorted((o for o in week.observations.get("steps", []) if o.quality == "ok"),
                   key=lambda o: o.timestamp_utc)
    days = window_days(cfg.window_start, cfg.window_end)
    daily = {}
    for day, ds, de in days:
        vals = [o.value for o in steps if ds <= o.timestamp_utc < de]
        cov = 100 * len(vals) / minutes_between(ds, de)
        daily[day.isoformat()] = {"steps_total": round(sum(vals)) if vals else None,
                                  "steps_coverage_pct": _r(cov)}
    good = [f["steps_total"] for f in daily.values()
            if f["steps_total"] is not None
            and f["steps_coverage_pct"] >= rules.data_quality.good_day_coverage_pct]
    baselines = {"steps_daily_median": float(median(good))} if good else {}
    events = []
    bout = {o.timestamp_utc: o.value for o in steps
            if o.value >= rules.activity.bout_steps_per_min}
    for rs, re_, n in runs(sorted(bout)):
        if n >= rules.activity.bout_min_minutes:
            vals = [v for t, v in bout.items() if rs <= t < re_]
            events.append({"kind": "activity_bout", "start_utc": rs.isoformat(),
                           "end_utc": re_.isoformat(), "duration_min": n,
                           "steps_per_min_mean": _r(mean(vals)), "evidence_refs": [ref]})
    totals = [f["steps_total"] for f in daily.values() if f["steps_total"] is not None]
    metrics = [
        Metric(name="steps_daily_mean", value=round(mean(totals)) if totals else None,
               unit="steps/day", scope=f"{len(totals)} of {len(days)} days", evidence_ref=ref),
        Metric(name="steps_daily_median", value=baselines.get("steps_daily_median"),
               unit="steps/day", scope=f"{len(good)} days with good coverage", evidence_ref=ref),
    ]
    return DomainResult(domain="activity", status=_status(state, "activity"), metrics=metrics,
                        baselines=baselines, daily_features=daily, events=events)


def analyze_activity(state: AgentState, ctx: RunContext) -> dict:
    return _guard(state, "analyze_activity", ("activity",),
                  lambda: {"activity": compute_activity(state, ctx)})


# ---- sleep -------------------------------------------------------------------------------------

def compute_sleep(state: AgentState, ctx: RunContext) -> DomainResult:
    week = state.week
    ref = week.source_calls.get("sleep", "")
    nights = {}
    for s in sorted(week.sleep, key=lambda s: s.start_utc):
        nights[s.night_of.isoformat()] = {
            "asleep_h": _r(s.minutes_asleep / 60, 2),
            "efficiency_pct": s.efficiency_pct,
            "deep_min": s.deep_min, "rem_min": s.rem_min, "light_min": s.light_min,
            "bed_utc_hour": _r(s.start_utc.hour + s.start_utc.minute / 60, 2),
        }
    hours = [n["asleep_h"] for n in nights.values()]
    baselines = {"sleep_median_h": _r(median(hours), 2)} if hours else {}
    metrics = [
        Metric(name="sleep_mean", value=_r(mean(hours)) if hours else None, unit="h",
               scope=f"{len(hours)} nights", evidence_ref=ref),
        Metric(name="sleep_efficiency_mean",
               value=_r(mean(n["efficiency_pct"] for n in nights.values())) if nights else None,
               unit="%", scope=f"{len(hours)} nights", evidence_ref=ref),
    ]
    events = [{"kind": "night", "night_of": k, "start_utc": s.start_utc.isoformat(),
               "end_utc": s.end_utc.isoformat(), "asleep_h": nights[k]["asleep_h"],
               "evidence_refs": [ref]}
              for k, s in ((s.night_of.isoformat(), s) for s in week.sleep)]
    return DomainResult(domain="sleep", status=_status(state, "sleep"), metrics=metrics,
                        baselines=baselines, daily_features=nights, events=events)


def analyze_sleep(state: AgentState, ctx: RunContext) -> dict:
    return _guard(state, "analyze_sleep", ("sleep",), lambda: {"sleep": compute_sleep(state, ctx)})


# ---- physiology: EDA + skin temperature -------------------------------------------------------

def _daily_means(rows, days):
    out = {}
    for day, ds, de in days:
        vals = [o.value for o in rows if ds <= o.timestamp_utc < de]
        out[day.isoformat()] = {"mean": _r(mean(vals), 2) if vals else None,
                                "coverage_pct": _r(100 * len(vals) / minutes_between(ds, de))}
    return out


def compute_physiology(state: AgentState, ctx: RunContext) -> dict[str, DomainResult]:
    cfg, week, rules = state.config, state.week, ctx.rules
    days = window_days(cfg.window_start, cfg.window_end)
    eda = sorted((o for o in week.observations.get("eda", []) if o.quality == "ok"),
                 key=lambda o: o.timestamp_utc)
    temp = [o for o in week.observations.get("skin_temp", []) if o.quality == "ok"]
    hr = {o.timestamp_utc: o.value for o in week.observations.get("heart_rate", [])
          if o.quality == "ok"}
    steps = {o.timestamp_utc: o.value for o in week.observations.get("steps", [])
             if o.quality == "ok"}
    eda_ref = week.source_calls.get("eda", "")
    temp_ref = week.source_calls.get("skin_temp", "")
    out = {}

    eda_daily = _daily_means(eda, days)
    eda_base = median(o.value for o in eda) if eda else None
    events = []
    if eda_base is not None:
        high = {o.timestamp_utc: o.value for o in eda
                if o.value >= eda_base + rules.physiology.eda_rise_us}
        for rs, re_, n in runs(sorted(high)):
            if n < rules.physiology.min_eda_rise_minutes:
                continue
            ts = [t for t in high if rs <= t < re_]
            hr_vals = [hr[t] for t in ts if t in hr]
            st_vals = [steps[t] for t in ts if t in steps]
            events.append({
                "kind": "eda_rise", "start_utc": rs.isoformat(), "end_utc": re_.isoformat(),
                "duration_min": n, "eda_mean": _r(mean(high[t] for t in ts), 2),
                "hr_mean": _r(mean(hr_vals)) if hr_vals else None,
                "steps_per_min_mean": _r(mean(st_vals)) if st_vals else None,
                "evidence_refs": [r for r in (eda_ref, week.source_calls.get("heart_rate"),
                                              week.source_calls.get("steps")) if r],
            })
    out["stress_eda"] = DomainResult(
        domain="stress_eda", status=_status(state, "stress_eda"),
        metrics=[Metric(name="eda_median", value=_r(eda_base, 2), unit="uS", scope="week",
                        evidence_ref=eda_ref)],
        baselines={"eda_median": _r(eda_base, 2)} if eda_base is not None else {},
        daily_features=eda_daily, events=events)

    temp_daily = _daily_means(temp, days)
    temp_base = median(o.value for o in temp) if temp else None
    out["skin_temp"] = DomainResult(
        domain="skin_temp", status=_status(state, "skin_temp"),
        metrics=[Metric(name="skin_temp_median", value=_r(temp_base, 2), unit="degC",
                        scope="week", evidence_ref=temp_ref)],
        baselines={"skin_temp_median": _r(temp_base, 2)} if temp_base is not None else {},
        daily_features=temp_daily, events=[])
    return out


def analyze_physiology(state: AgentState, ctx: RunContext) -> dict:
    return _guard(state, "analyze_physiology", ("stress_eda", "skin_temp"),
                  lambda: compute_physiology(state, ctx))


# ---- medication --------------------------------------------------------------------------------

def compute_medication(state: AgentState, ctx: RunContext) -> DomainResult:
    week = state.week
    status = _status(state, "medication")
    if status == "not_available":
        return _empty("medication", "not_available")
    ref = week.source_calls.get("medications", "")
    doses = sorted(week.doses, key=lambda d: d.scheduled_utc)
    taken = [d for d in doses if d.taken_utc is not None]
    events, streak = [], []
    for d in [*doses, None]:  # sentinel closes the last streak
        if d is not None and d.taken_utc is None:
            streak.append(d)
            continue
        if streak:
            events.append({"kind": "missed_dose_run",
                           "start_utc": streak[0].scheduled_utc.isoformat(),
                           "end_utc": streak[-1].scheduled_utc.isoformat(),
                           "count": len(streak),
                           "scheduled": [x.scheduled_utc.isoformat() for x in streak],
                           "evidence_refs": [ref]})
            streak = []
    late = [d for d in taken if d.taken_utc - d.scheduled_utc > timedelta(minutes=60)]
    for d in late:
        events.append({"kind": "late_dose", "start_utc": d.scheduled_utc.isoformat(),
                       "end_utc": d.taken_utc.isoformat(),
                       "delay_min": int((d.taken_utc - d.scheduled_utc).total_seconds() // 60),
                       "evidence_refs": [ref]})
    adherence = _r(100 * len(taken) / len(doses)) if doses else None
    metrics = [
        Metric(name="medication_adherence", value=adherence, unit="%",
               scope=f"{len(taken)} of {len(doses)} doses", evidence_ref=ref),
        Metric(name="doses_scheduled", value=len(doses), unit="doses", scope="week",
               evidence_ref=ref),
    ]
    return DomainResult(domain="medication", status=status, metrics=metrics, baselines={},
                        daily_features={}, events=events)


def analyze_medication(state: AgentState, ctx: RunContext) -> dict:
    return _guard(state, "analyze_medication", ("medication",),
                  lambda: {"medication": compute_medication(state, ctx)})
