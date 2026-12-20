"""assemble_report: build the full weekly report JSON from state (design §2.5 #6).
All numbers, anomalies, evidence and data-quality issues come from code; narrative fields are
filled with template text here and may later be rewritten by write_narrative."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from functools import cache
from pathlib import Path
from statistics import mean

from agent.report.narrative import fallback_narrative, notable_text
from agent.report.text import iso, window_words
from agent.state import ALL_DOMAINS, AgentState

SCHEMA_PATH = Path(__file__).resolve().parents[1] / "schemas" / "weekly-report.schema.json"
DISCLAIMER = ("Synthetic data. Draft for clinician review; "
              "not a diagnosis or treatment recommendation.")
AGENT_VERSION = "1.0.0"
DATA_CONTRACT = "sandbox v0"
DOMAIN_OF = {
    "HIGH_HR_AT_REST": "heart_rate", "LOW_HR_EPISODE": "heart_rate",
    "ELEVATED_RESTING_HR": "heart_rate", "POOR_SLEEP_STREAK": "sleep",
    "MISSED_MEDICATION": "medication", "LOW_ACTIVITY_DAY": "activity",
    "STRESS_EPISODE": "stress_eda",
}
KEY_METRICS = (("heart_rate", "resting_hr_mean"), ("activity", "steps_daily_mean"),
               ("sleep", "sleep_mean"), ("medication", "medication_adherence"))


@cache
def report_schema() -> dict:
    return json.loads(SCHEMA_PATH.read_text())


def _metric(m) -> dict:
    return {"name": m.name, "value": m.value, "unit": m.unit, "scope": m.scope,
            "evidence_ref": m.evidence_ref}


def build_report(state: AgentState, max_questions: int, audit_ref: str = "",
                 now: datetime | None = None, good_day_coverage_pct: float | None = None) -> dict:
    """``good_day_coverage_pct``: the data-quality threshold, recorded as a metric on
    insufficient-data domains so the number quoted in their reason is a structured fact."""
    if good_day_coverage_pct is None:
        from agent.rules import load_rules

        good_day_coverage_pct = load_rules().data_quality.good_day_coverage_pct
    cfg, week, dq = state.config, state.week, state.data_quality
    dr = state.domain_results
    anomalies = [{
        "anomaly_id": a.anomaly_id, "type": a.type, "severity": a.severity,
        "start_utc": iso(a.start_utc), "end_utc": iso(a.end_utc),
        "description": a.description, "rule_id": a.rule_id, "confidence": a.confidence,
        "evidence": [e.model_dump() for e in a.evidence],
        "data_quality_caveat": a.data_quality_caveat,
    } for a in state.anomalies]
    issues = [{
        "issue_id": i.issue_id, "type": i.type, "device": i.device, "modalities": i.modalities,
        "start_utc": iso(i.start_utc), "end_utc": iso(i.end_utc),
        "coverage_pct": i.coverage_pct, "impact": i.impact, "evidence_refs": i.evidence_refs,
    } for i in dq.issues]

    key_metrics = []
    for domain, name in KEY_METRICS:
        res = dr.get(domain)
        m = next((m for m in res.metrics if m.name == name), None) if res else None
        if m is not None and m.value is not None:
            key_metrics.append(_metric(m))
    hr_cov = [day["heart_rate"] for day in dq.coverage.values()]
    if hr_cov:
        key_metrics.append({"name": "hr_coverage", "value": round(mean(hr_cov), 1), "unit": "%",
                            "scope": "week", "evidence_ref":
                            week.source_calls.get("heart_rate", week.source_calls["profile"])})

    domains = []
    for domain in ALL_DOMAINS:
        res = dr.get(domain)
        own = [a for a in anomalies if DOMAIN_OF[a["type"]] == domain]
        if own:
            status = "findings"
        elif res is not None:
            status = res.status
        else:
            reason = dq.unusable_reasons.get(domain, "")
            status = "not_available" if reason.startswith("not_available") \
                else "insufficient_data"
        findings = [{"text": a["description"],
                     "evidence_refs": sorted({e["tool_call_id"] for e in a["evidence"]}),
                     "related_anomaly_ids": [a["anomaly_id"]]} for a in own]
        findings += [{"text": notable_text(n),
                      "evidence_refs": sorted({e.tool_call_id for e in n.evidence})}
                     for n in state.notable_events if n.domain == domain]
        metrics = [_metric(m) for m in res.metrics if m.value is not None] if res else []
        if status == "insufficient_data" and domain in dq.unusable_reasons:
            reason = dq.unusable_reasons[domain]
            findings.append({"text": f"Insufficient data: {reason}.",
                             "evidence_refs": [week.source_calls["profile"]]})
            if "coverage" in reason:
                metrics.append({"name": "good_day_coverage_threshold",
                                "value": good_day_coverage_pct, "unit": "%",
                                "scope": "per-day coverage needed for a usable day",
                                "evidence_ref": week.source_calls["profile"]})
        domains.append({"domain": domain, "status": status, "metrics": metrics,
                        "findings": findings})

    report = {
        "schema_version": "1.0",
        "report_id": f"WR-{cfg.patient_id}-{cfg.window_start:%Y-%m-%d}",
        "status": "draft_pending_review",
        "generated_at_utc": iso(now or datetime.now(UTC)),
        "patient": {"patient_id": week.patient.patient_id, "age_band": week.patient.age_band,
                    "sex": week.patient.sex},
        "period": {"start_utc": iso(cfg.window_start), "end_utc": iso(cfg.window_end),
                   "days": (cfg.window_end - cfg.window_start).days},
        "overview": {"attention_level": state.attention_level or "routine", "summary": "",
                     "key_metrics": key_metrics},
        "domains": domains,
        "anomalies": anomalies,
        "data_quality": issues,
        "questions_for_clinician": [],
        "disclaimer": DISCLAIMER,
        "provenance": {
            "run_id": cfg.run_id, "agent_version": AGENT_VERSION, "data_contract": DATA_CONTRACT,
            "llm_models": sorted(set(state.llm_models_used)),
            "tool_calls": [{"id": r.id, "tool": r.tool, "params": r.args}
                           for r in state.tool_calls if r.status in ("ok", "no_data")],
            "audit_log_ref": audit_ref,
        },
        "review": {"required": True, "reviewed_by": None, "reviewed_at_utc": None,
                   "decision": None, "comments": None},
    }
    # Template narrative first, so the report is complete even if no LLM ever runs.
    narrative = fallback_narrative(report, max_questions)
    if state.candidate_questions:  # from investigate, already validated against existing ids
        narrative["questions"] = [q.model_dump() for q in state.candidate_questions][:max_questions]
    report["overview"]["summary"] = narrative["summary"]
    report["questions_for_clinician"] = narrative["questions"]
    for d in report["domains"]:
        for k, f in enumerate(d["findings"]):
            f["text"] = narrative["findings"].get(f"{d['domain']}[{k}]", f["text"])
    if state.knowledge is not None:  # P2 only (ADR 0021): cited background, history, relations
        from agent.report.knowledge import section_from_state

        report["schema_version"] = "2.0"
        report["knowledge"] = section_from_state(state.knowledge, state.relations)
    return report


__all__ = ["DISCLAIMER", "build_report", "report_schema", "window_words"]
