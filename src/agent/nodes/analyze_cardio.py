"""Node 3a, analyze_cardio: the "vitals" analyzer (design §2.5 #3a). Deterministic, no LLM.

Computes metrics, personal baselines and candidate events for heart rate. It does NOT decide
anomalies: that is ``detect_anomalies`` (one rule registry, design §2.7). Candidate runs carry the
steps measured in the same minutes, so the detector can tell rest from exercise.

- Resting HR per day = mean of artifact-free samples that are inside the night window
  (00:00-06:00) AND inside a recorded sleep session (``resting_hr_method`` in agent.toml).
  Deviation from design §2.5, which used the whole 00:00-06:00 window: after a late bedtime that
  window contains awake minutes (SYN-0003: 71 bpm vs 62 bpm while asleep), which would raise false
  ELEVATED_RESTING_HR flags. Requires >= ``min_resting_minutes`` asleep-in-window minutes with
  >= ``min_night_coverage_pct`` coverage, else None (not guessed). If the sleep stream is missing,
  falls back to the plain night window.
- Personal baseline = median of the week's nightly means (FR-6: from data, never from the profile).
- Candidate runs: >= ``min_run_minutes`` minutes with HR >= ``high_hr_bpm`` or < ``low_hr_bpm``,
  bridging dips of at most ``max_dip_minutes`` (review C1: minute-to-minute noise around the
  threshold must not split a sustained episode). Run statistics use ALL samples in the run
  window, dips included. Samples flagged ``artifact`` are excluded (data-quality issues).
Failure: any exception -> domain ``insufficient_data`` + error; the run continues (§2.5).
"""

from __future__ import annotations

from datetime import datetime, time, timedelta
from statistics import mean, median

from agent.graph import RunContext
from agent.nodes._timeseries import minutes_between, runs, window_days
from agent.state import AgentState, DomainResult, Metric

DOMAIN = "heart_rate"


def _r(x: float | None) -> float | None:
    return None if x is None else round(x, 1)


def compute_cardio(state: AgentState, ctx: RunContext) -> DomainResult:
    cfg, week, rules = state.config, state.week, ctx.rules.cardio
    hr_ref = week.source_calls.get("heart_rate", "")
    steps_ref = week.source_calls.get("steps")
    hr = sorted((o for o in week.observations.get("heart_rate", []) if o.quality == "ok"),
                key=lambda o: o.timestamp_utc)
    steps = {o.timestamp_utc: o.value for o in week.observations.get("steps", [])
             if o.quality == "ok"}
    days = window_days(cfg.window_start, cfg.window_end)
    sleep_known = "sleep" in week.source_calls

    daily: dict[str, dict[str, float | None]] = {}
    for day, ds, de in days:
        in_day = [o.value for o in hr if ds <= o.timestamp_utc < de]
        midnight = datetime.combine(day, time(), ds.tzinfo)
        ns = max(ds, midnight + timedelta(hours=rules.night_start_hour))
        ne = min(de, midnight + timedelta(hours=rules.night_end_hour))
        intervals = [(ns, ne)]
        if rules.resting_hr_method == "asleep_in_night_window" and sleep_known:
            intervals = [(max(ns, s.start_utc), min(ne, s.end_utc)) for s in week.sleep
                         if s.start_utc < ne and ns < s.end_utc]
        expected = sum(max(minutes_between(a, b), 0) for a, b in intervals)
        night = [o.value for o in hr if any(a <= o.timestamp_utc < b for a, b in intervals)]
        night_cov = 100 * len(night) / expected if expected else 0.0
        enough = (expected >= rules.min_resting_minutes
                  and night_cov >= rules.min_night_coverage_pct)
        daily[day.isoformat()] = {
            "resting_hr": _r(mean(night)) if night and enough else None,
            "resting_minutes": expected,
            "night_coverage_pct": _r(night_cov),
            "mean_hr": _r(mean(in_day)) if in_day else None,
            "max_hr": max(in_day) if in_day else None,
            "min_hr": min(in_day) if in_day else None,
            "hr_coverage_pct": _r(100 * len(in_day) / minutes_between(ds, de)),
        }

    resting = [d["resting_hr"] for d in daily.values() if d["resting_hr"] is not None]
    baselines = {}
    if resting:
        baselines = {"resting_hr_median": _r(median(resting)), "resting_hr_mean": _r(mean(resting))}

    events = []
    for kind, test in (("hr_high_run", lambda v: v >= rules.high_hr_bpm),
                       ("hr_low_run", lambda v: v < rules.low_hr_bpm)):
        hits = sorted(o.timestamp_utc for o in hr if test(o.value))
        for rs, re_, n in runs(hits, rules.max_dip_minutes):
            if n < rules.min_run_minutes:
                continue
            window = [o for o in hr if rs <= o.timestamp_utc < re_]
            vals = [o.value for o in window]
            st = [steps[o.timestamp_utc] for o in window if o.timestamp_utc in steps]
            events.append({
                "kind": kind,
                "start_utc": rs.isoformat(),
                "end_utc": re_.isoformat(),
                "duration_min": n,
                "n_samples": len(vals),
                "hr_mean": _r(mean(vals)),
                ("hr_max" if kind == "hr_high_run" else "hr_min"):
                    max(vals) if kind == "hr_high_run" else min(vals),
                "steps_per_min_mean": _r(mean(st)) if st else None,
                "steps_coverage_pct": _r(100 * len(st) / n),
                "minutes_past_threshold": sum(1 for v in vals if test(v)),
                "max_dip_minutes": rules.max_dip_minutes,
                "evidence_refs": [r for r in (hr_ref, steps_ref) if r],
            })

    n_days = len(days)
    method = ("asleep 00:00-06:00" if rules.resting_hr_method == "asleep_in_night_window"
              and sleep_known else "00:00-06:00")
    scope = f"{len(resting)} of {n_days} days, {method}"
    metrics = [
        Metric(name="resting_hr_mean", value=baselines.get("resting_hr_mean"), unit="bpm",
               scope=scope, evidence_ref=hr_ref),
        Metric(name="resting_hr_baseline_median", value=baselines.get("resting_hr_median"),
               unit="bpm", scope=scope, evidence_ref=hr_ref),
        Metric(name="days_with_resting_hr", value=len(resting), unit="days",
               scope=f"of {n_days}", evidence_ref=hr_ref),
    ]
    if hr:
        peak = max(hr, key=lambda o: o.value)
        metrics.append(Metric(name="hr_max_week", value=peak.value, unit="bpm",
                              scope=f"{peak.timestamp_utc:%Y-%m-%d %H:%M} UTC",
                              evidence_ref=hr_ref))

    usable = DOMAIN in state.data_quality.usable_domains
    return DomainResult(domain=DOMAIN, status="no_findings" if usable else "insufficient_data",
                        metrics=metrics, baselines=baselines, daily_features=daily, events=events)


def analyze_cardio(state: AgentState, ctx: RunContext) -> dict:
    results = dict(state.domain_results)
    try:
        results[DOMAIN] = compute_cardio(state, ctx)
        return {"domain_results": results}
    except Exception as exc:  # design §2.5: domain error -> insufficient_data, run continues
        results[DOMAIN] = DomainResult(domain=DOMAIN, status="insufficient_data", metrics=[],
                                       baselines={}, daily_features={}, events=[])
        return {"domain_results": results,
                "errors": [*state.errors, f"analyze_cardio: {type(exc).__name__}: {exc}"]}
