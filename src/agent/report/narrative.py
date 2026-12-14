"""Narrative fields of the report: deterministic template text (fallback_narrative, FR-14) and
applying an LLM-written narrative. Template sentences only use numbers copied from the report's
evidence values, so they pass the guardrail by construction.

Narrative format (what write_narrative returns, what reviewers may edit):
    {"summary": str,
     "findings": {"<domain>[<index>]": str, ...},
     "questions": [{"question": str, "related_ids": [str, ...]}, ...]}
"""

from __future__ import annotations

import copy

from agent.report.text import day_words, fmt_num, hhmm, join_words, parse_iso, window_words

SEVERITY_ORDER = {"urgent-review": 0, "review": 1, "info": 2}
DEVICE_NAME = {"fitbit": "Fitbit", "empatica": "Empatica", "app": "medication app"}


def _vals(a: dict) -> dict:
    out = {}
    for ev in a["evidence"]:
        out.update(ev.get("values") or {})
    return out


def anomaly_sentence(a: dict) -> str:
    v, s, e = _vals(a), parse_iso(a["start_utc"]), parse_iso(a["end_utc"])
    when = window_words(s, e)
    t = a["type"]
    if t == "HIGH_HR_AT_REST":
        return (f"Heart rate averaged {fmt_num(v['hr_mean_bpm'])} bpm (max "
                f"{fmt_num(v['hr_max_bpm'])} bpm) for {fmt_num(v['duration_min'])} minutes "
                f"while at rest "
                f"on {when}.")
    if t == "LOW_HR_EPISODE":
        return (f"Heart rate averaged {fmt_num(v['hr_mean_bpm'])} bpm (min "
                f"{fmt_num(v['hr_min_bpm'])} bpm) for {fmt_num(v['duration_min'])} minutes "
                f"on {when}.")
    if t == "ELEVATED_RESTING_HR":
        days = [k.removeprefix("resting_hr_") for k in v if k.startswith("resting_hr_2")]
        from datetime import date

        dd = join_words([day_words(date.fromisoformat(d)) for d in days])
        return (f"Resting heart rate was at least {fmt_num(v['delta_threshold_bpm'])} bpm above "
                f"the personal baseline of {fmt_num(v['baseline_bpm'])} bpm on {dd}.")
    if t == "POOR_SLEEP_STREAK":
        return (f"Sleep was under {fmt_num(v['threshold_h'])} hours on "
                f"{fmt_num(v['nights'])} consecutive "
                f"nights ({window_words(s, e)}).")
    if t == "MISSED_MEDICATION":
        return (f"{fmt_num(v['doses_missed'])} consecutive scheduled doses have no intake record "
                f"({day_words(s.date())} {hhmm(s)} to {day_words(e.date())} {hhmm(e)} UTC).")
    if t == "LOW_ACTIVITY_DAY":
        return (f"Steps on {day_words(s.date())} ({fmt_num(v['steps_total'])}) were far below the "
                f"personal median of {fmt_num(v['median_steps'])} steps/day.")
    if t == "STRESS_EPISODE":
        return (f"EDA averaged {fmt_num(v['eda_mean_us'])} uS with heart rate "
                f"{fmt_num(v['hr_mean_bpm'])} bpm at rest on {when}.")
    return a["description"]


def dq_sentence(i: dict) -> str:
    return i["impact"].split(": ", 1)[0].rstrip(".") + "."  # ": " so "00:00" stays intact


def notable_text(n) -> str:
    return f"{window_words(n.start_utc, n.end_utc)}: {n.why_not_flagged}"


def template_questions(anomalies: list[dict], dq: list[dict], limit: int) -> list[dict]:
    qs = []
    for a in sorted(anomalies, key=lambda a: SEVERITY_ORDER[a["severity"]]):
        s, e = parse_iso(a["start_utc"]), parse_iso(a["end_utc"])
        day, span = day_words(s.date()), f"{hhmm(s)}–{hhmm(e)} UTC"
        q = {
            "HIGH_HR_AT_REST": f"Is anything known about the patient's activity or symptoms on "
                               f"{day} around {span}?",
            "LOW_HR_EPISODE": f"Is anything known about the patient's condition on {day} "
                              f"around {span}?",
            "ELEVATED_RESTING_HR": f"Was anything different for the patient around {day} (for "
                                   f"example illness, travel or a schedule change)?",
            "POOR_SLEEP_STREAK": f"Is anything known about the patient's sleep or schedule "
                                 f"during the nights from {day}?",
            "MISSED_MEDICATION": f"Were the doses on {day} missed, or taken without being "
                                 f"logged?",
            "LOW_ACTIVITY_DAY": f"Is anything known about the patient's activity on {day}?",
            "STRESS_EPISODE": f"Is anything known about the patient's situation on {day} "
                              f"around {span}?",
        }.get(a["type"])
        if q:
            qs.append({"question": q, "related_ids": [a["anomaly_id"]]})
    for i in dq:
        if i["type"] == "DATA_GAP":
            d = day_words(parse_iso(i["start_utc"]).date())
            qs.append({"question": f"Was the {DEVICE_NAME.get(i['device'], i['device'])} "
                                   f"removed on purpose on {d}?",
                       "related_ids": [i["issue_id"]]})
    return qs[:limit]


def fallback_narrative(report: dict, limit: int) -> dict:
    """Complete narrative from templates only (no LLM)."""
    anomalies = sorted(report["anomalies"], key=lambda a: SEVERITY_ORDER[a["severity"]])
    parts = [anomaly_sentence(a) for a in anomalies]
    if not anomalies:
        insufficient = [d["domain"] for d in report["domains"]
                        if d["status"] == "insufficient_data"]
        parts.append("No anomalies were flagged this week." if not insufficient else
                     "No anomalies were flagged, but some domains had insufficient data.")
    parts += [dq_sentence(i) for i in report["data_quality"] if i["type"] == "DATA_GAP"]
    km = {m["name"]: m for m in report["overview"]["key_metrics"]}
    facts = []
    if km.get("resting_hr_mean", {}).get("value") is not None:
        facts.append(f"mean resting heart rate {fmt_num(km['resting_hr_mean']['value'])} bpm")
    if km.get("steps_daily_mean", {}).get("value") is not None:
        facts.append(f"mean {fmt_num(km['steps_daily_mean']['value'])} steps/day")
    if km.get("sleep_mean", {}).get("value") is not None:
        facts.append(f"mean sleep {fmt_num(km['sleep_mean']['value'])} h")
    if facts:
        parts.append(f"Week overview: {join_words(facts)}.")
    summary = " ".join(parts)
    while len(summary) > 900 and len(parts) > 1:  # schema limit: drop lowest-priority text
        parts.pop(-2 if facts else -1)
        summary = " ".join(parts)
    findings = {}
    for d in report["domains"]:
        for k, f in enumerate(d["findings"]):
            findings[f"{d['domain']}[{k}]"] = f["text"]
    return {"summary": summary, "findings": findings,
            "questions": template_questions(report["anomalies"], report["data_quality"], limit)}


def extract_narrative(report: dict) -> dict:
    out = {
        "summary": report["overview"]["summary"],
        "findings": {f"{d['domain']}[{k}]": f["text"]
                     for d in report["domains"] for k, f in enumerate(d["findings"])},
        "questions": copy.deepcopy(report["questions_for_clinician"]),
    }
    if report.get("knowledge"):  # P2: explanation and relation texts are narrative too
        from agent.report.knowledge import extract_texts

        out |= extract_texts(report)
    return out


def apply_narrative(report: dict, narrative: dict) -> dict:
    """Return a copy of the report with narrative fields replaced. Unknown finding keys are
    ignored (structure is owned by code); missing keys keep their current text."""
    out = copy.deepcopy(report)
    if isinstance(narrative.get("summary"), str):
        out["overview"]["summary"] = narrative["summary"]
    texts = narrative.get("findings") or {}
    for d in out["domains"]:
        for k, f in enumerate(d["findings"]):
            key = f"{d['domain']}[{k}]"
            if isinstance(texts.get(key), str):
                f["text"] = texts[key]
    if isinstance(narrative.get("questions"), list):
        out["questions_for_clinician"] = [
            {"question": str(q.get("question", "")),
             "related_ids": [str(x) for x in q.get("related_ids", [])]}
            for q in narrative["questions"] if isinstance(q, dict)]
    if out.get("knowledge"):
        from agent.report.knowledge import apply_texts

        apply_texts(out, narrative)
    return out
