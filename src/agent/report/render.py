"""Deterministic Markdown rendering of the report JSON (design §1.3). The LLM never formats the
final Markdown: everything shown here comes from the JSON."""

from __future__ import annotations

from agent.report.text import day_words, fmt_num, parse_iso, window_words

BADGE = {"urgent-review": "🔴 URGENT REVIEW", "review": "🟠 REVIEW", "routine": "🟢 ROUTINE"}
SEV = {"urgent-review": "🔴 urgent-review", "review": "🟠 review", "info": "⚪ info"}
NAMES = {"heart_rate": "Heart rate", "activity": "Activity", "sleep": "Sleep",
         "stress_eda": "Stress (EDA)", "skin_temp": "Skin temperature", "medication": "Medication"}
STATUS = {"no_findings": "no findings", "findings": "findings",
          "insufficient_data": "insufficient data", "not_available": "not available"}
TYPE_NAMES = {
    "HIGH_HR_AT_REST": "High heart rate at rest", "LOW_HR_EPISODE": "Low heart rate",
    "ELEVATED_RESTING_HR": "Elevated resting heart rate", "POOR_SLEEP_STREAK": "Short-sleep streak",
    "MISSED_MEDICATION": "Missed medication", "LOW_ACTIVITY_DAY": "Low-activity day",
    "STRESS_EPISODE": "Stress episode (EDA)",
}


def render_markdown(r: dict) -> str:
    p, ov, rv = r["patient"], r["overview"], r["review"]
    start, end = parse_iso(r["period"]["start_utc"]), parse_iso(r["period"]["end_utc"])
    status_line = {"draft_pending_review": "**DRAFT: pending clinician review.**",
                   "reviewed": f"**Reviewed by {rv['reviewed_by']}** "
                               f"({rv['decision']}, {rv['reviewed_at_utc']}).",
                   "rejected": f"**REJECTED by {rv['reviewed_by']}** ({rv['reviewed_at_utc']})."}
    lines = [
        f"> {status_line[r['status']]} {r['disclaimer']}", "",
        f"# Weekly report: {p['patient_id']} ({p['sex']}, {p['age_band']}) · "
        f"{day_words(start.date())} – "
        f"{day_words(end.date().fromordinal(end.date().toordinal() - 1))}"
        f" {start.year} (UTC)",
        f"**Attention: {BADGE[ov['attention_level']]}**", "",
        ov["summary"], "",
        "| Key metric | Value | Scope |", "|---|---|---|",
    ]
    lines += [f"| {m['name'].replace('_', ' ')} | {fmt_num(m['value'])} {m['unit']} | "
              f"{m['scope']} |" for m in ov["key_metrics"]]
    lines += ["", "## Anomalies"]
    if r["anomalies"]:
        lines += ["| # | Type | Severity | When (UTC) | Evidence | Confidence |",
                  "|---|---|---|---|---|---|"]
        for a in r["anomalies"]:
            ev = " ".join(e["statement"] for e in a["evidence"])
            cav = f" *Caveat: {a['data_quality_caveat']}*" if a["data_quality_caveat"] else ""
            when = window_words(parse_iso(a["start_utc"]), parse_iso(a["end_utc"]))
            lines.append(f"| {a['anomaly_id']} | {TYPE_NAMES.get(a['type'], a['type'])} | "
                         f"{SEV[a['severity']]} | {when} | {ev} Rule `{a['rule_id']}`.{cav} | "
                         f"{a['confidence']} |")
    else:
        lines.append("None flagged.")
    lines += ["", "## By domain"]
    for d in r["domains"]:
        texts = " ".join(f["text"].rstrip(".") + "." for f in d["findings"])
        lines.append(f"- **{NAMES[d['domain']]}:** {STATUS[d['status']]}"
                     + (f". {texts}" if texts else "."))
    lines += ["", "## Data quality"]
    if r["data_quality"]:
        lines += ["| # | Issue | When (UTC) | Coverage | Impact |", "|---|---|---|---|---|"]
        for i in r["data_quality"]:
            cov = f"{fmt_num(i['coverage_pct'])} %" if i["coverage_pct"] is not None else "–"
            lines.append(f"| {i['issue_id']} | {i['type']} ({i['device']}: "
                         f"{', '.join(i['modalities'])}) | "
                         f"{window_words(parse_iso(i['start_utc']), parse_iso(i['end_utc']))} | "
                         f"{cov} | {i['impact']} |")
    else:
        lines.append("No data-quality issues.")
    if r.get("knowledge"):
        lines += knowledge_lines(r)
    lines += ["", "## Questions for the clinician"]
    qs = r["questions_for_clinician"]
    lines += [f"{k}. {q['question']} *({', '.join(q['related_ids'])})*"
              for k, q in enumerate(qs, 1)] or ["None."]
    pv = r["provenance"]
    lines += ["", f"<sub>Report {r['report_id']} · run {pv['run_id']} · "
                  f"model(s): {', '.join(pv['llm_models']) or 'none (deterministic)'} · "
                  f"data contract {pv['data_contract']} · {len(pv['tool_calls'])} tool calls · "
                  f"audit log {pv['audit_log_ref']} · review: "
                  f"{rv['decision'] or 'pending'}</sub>", ""]
    return "\n".join(lines)


def knowledge_lines(r: dict) -> list[str]:
    """P2 (ADR 0021): cited background, cross-domain relations, earlier weeks, references.
    Citation ids are rendered as [source, section] / [Patient history, week]."""
    from agent.report.knowledge import render_citations

    k = r["knowledge"]
    lines = ["", "## Background and context (cited)"]
    if k["status"] != "ok":
        return lines + [f"*References unavailable: {k['reason']}*"]
    if not (k["explanations"] or k["relations"]):
        return lines + ["No references were retrieved for this week's findings."]
    for e in k["explanations"]:
        lines.append(f"- **{e['target']}:** {render_citations(e['text'], r)}")
    if k["relations"]:
        lines += ["", "**Findings that co-occur** (timing only; no cause is implied):"]
        lines += [f"- **{x['relation_id']}** ({', '.join(x['ids'])}): "
                  f"{render_citations(x['text'], r)}" for x in k["relations"]]
    if k["history"]:
        simulated = any(h["review_source"] == "simulated" for h in k["history"])
        lines += ["", "*Earlier weeks are cited from this patient's history of accepted reports"
                  + (" (some were accepted by a SIMULATED review, not a clinician)."
                     if simulated else ".") + "*"]
    if k["references"]:
        lines += ["", "**References**"]
        lines += [f"- {x['title']}, {x['section']} (v{x['doc_version']}; {x['source']})"
                  for x in k["references"]]
    return lines
