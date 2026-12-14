"""Error analysis (course Module 1): every failure is attributed to the node that caused it.

The rules are deterministic, so the tally is reproducible. Each failure keeps a short reason and
a pointer to its run's trace so it can be inspected by hand.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import asdict, dataclass

from agent.nodes.detect_anomalies import DOMAIN_OF
from agent.rules import Rules, load_rules
from agent.state import AgentState
from agent_eval.matching import Label, MatchResult, Reported, _dt

ANALYZER_OF = {"heart_rate": "analyze_cardio", "activity": "analyze_activity",
               "sleep": "analyze_sleep", "stress_eda": "analyze_physiology",
               "skin_temp": "analyze_physiology", "medication": "analyze_medication"}
# anomaly type -> the analyzer's candidate-window kind the rule is built on
CANDIDATE_KIND = {"HIGH_HR_AT_REST": "hr_high_run", "LOW_HR_EPISODE": "hr_low_run",
                  "STRESS_EPISODE": "eda_rise", "MISSED_MEDICATION": "missed_dose_run"}
BY_DESIGN = "below configured threshold (by design)"
WEAKNESS = "detector weakness"


def below_threshold(lab: Label, rules: Rules) -> str | None:
    """Why the injected event is below a configured threshold, or None if it is not."""
    p, c, d = lab.params, rules.cardio, rules.detection
    checks = {
        "tachycardia_episode": [("duration_min", "<", c.min_run_minutes, "min_run_minutes"),
                                ("bpm", "<", c.high_hr_bpm, "high_hr_bpm")],
        "bradycardia_episode": [("duration_min", "<", c.min_run_minutes, "min_run_minutes"),
                                ("bpm", ">=", c.low_hr_bpm, "low_hr_bpm")],
        "poor_sleep_streak": [("nights", "<", d.min_short_night_streak,
                               "min_short_night_streak")],
        "missed_medication": [("count", "<", d.min_missed_dose_streak, "min_missed_dose_streak")],
        "elevated_resting_hr": [("delta_bpm", "<", d.elevated_rhr_delta_bpm,
                                 "elevated_rhr_delta_bpm")],
        "stress_episode": [("duration_min", "<", rules.physiology.min_eda_rise_minutes,
                            "min_eda_rise_minutes")],
    }
    for key, op, limit, name in checks.get(lab.gen_type, []):
        v = p.get(key)
        if v is not None and (v < limit if op == "<" else v >= limit):
            return f"{key} {v:g} {op} {name} {limit:g}"
    return None


@dataclass(frozen=True)
class Failure:
    patient_id: str
    category: str     # missed_anomaly, false_positive, decoy_fp, severity, attention, ...
    node: str         # node blamed
    item: str         # label id or report item id
    reason: str
    run_dir: str = ""
    cause: str = ""   # missed anomalies: BY_DESIGN or WEAKNESS

    def as_dict(self) -> dict:
        return asdict(self)


def _missed_anomaly_node(lab: Label, state: AgentState, items: list[Reported]) -> tuple[str, str]:
    domain = DOMAIN_OF.get(lab.flag or "", "")
    dq = state.data_quality
    if state.status.value == "failed":
        return _failed_node(state), "run failed before detection"
    if dq is not None and domain and domain not in dq.usable_domains:
        return "assess_data_quality", f"domain {domain} marked unusable: " \
                                      f"{dq.unusable_reasons.get(domain, '?')}"
    res = state.domain_results.get(domain)
    if res is not None and res.status == "insufficient_data":
        return ANALYZER_OF.get(domain, "analyze_?"), f"{domain} analyzer returned insufficient_data"
    kind = CANDIDATE_KIND.get(lab.flag or "")
    if kind and res is not None:
        cands = [e for e in res.events if e.get("kind") == kind and e.get("start_utc")
                 and _dt(e["start_utc"]) < lab.end and lab.start < _dt(e["end_utc"])]
        if not cands:
            return ANALYZER_OF[domain], f"analyzer produced no {kind} candidate in the window"
    same_type = [r for r in items if r.type == lab.flag]
    if same_type:
        return "detect_anomalies", (f"{lab.flag} reported at another time "
                                    f"({same_type[0].start:%a %H:%M}-{same_type[0].end:%H:%M})")
    return "detect_anomalies", f"no rule fired for {lab.flag} ({lab.gen_type})"


def _failed_node(state: AgentState) -> str:
    for e in reversed(state.errors):
        head = e.split(":", 1)[0].strip()
        if head and " " not in head:
            return head
    return "unknown"


def attribute(pid: str, labels: list[Label], match: MatchResult, state: AgentState,
              items: list[Reported], expected_attention: str, run_dir: str = "",
              final_issues: list[dict] | None = None, draft_issues: list[dict] | None = None,
              llm_enabled: bool = False, rules: Rules | None = None) -> list[Failure]:
    out: list[Failure] = []
    rules = rules or load_rules()

    def add(category, node, item, reason, cause=""):
        out.append(Failure(pid, category, node, item, reason, run_dir, cause))

    if state.status.value == "failed":
        add("run_failed", _failed_node(state), "-", "; ".join(state.errors)[:200])
    for lab in match.missed:
        if lab.kind == "dq":
            add("missed_dq_issue", "assess_data_quality", lab.label_id,
                f"no {lab.flag} on {'/'.join(lab.modalities)} {lab.start:%a %H:%M}")
        else:
            node, why = _missed_anomaly_node(lab, state, items)
            design = below_threshold(lab, rules)
            add("missed_anomaly", node, lab.label_id,
                why + (f"; {design}" if design else ""), BY_DESIGN if design else WEAKNESS)
    for it in match.spurious:
        if it.kind == "dq":
            add("spurious_dq_issue", "assess_data_quality", it.item_id,
                f"{it.type} on {'/'.join(it.modalities)} {it.start:%a %H:%M} matches no label")
        else:
            add("false_positive", "detect_anomalies", it.item_id,
                f"{it.type} {it.start:%a %H:%M}-{it.end:%H:%M} matches no label")
    for lab, it in match.decoy_hits:
        add("decoy_fp", "detect_anomalies", it.item_id,
            f"{it.type} overlaps decoy {lab.label_id} ({lab.gen_type})")
    for lab, it in match.matched:
        if lab.kind == "anomaly" and lab.severity and it.severity != lab.severity:
            add("severity_mismatch", "detect_anomalies", it.item_id,
                f"severity {it.severity}, label says {lab.severity}")
    if state.attention_level and state.attention_level != expected_attention:
        missed = [f for f in out if f.category == "missed_anomaly"]
        if missed:  # a consequence of the miss, not a separate root cause
            add("attention_mismatch", missed[0].node, "-",
                f"attention {state.attention_level}, expected {expected_attention}",
                f"downstream of {missed[0].item}")
        else:
            add("attention_mismatch", "detect_anomalies", "-",
                f"attention {state.attention_level}, expected {expected_attention}", WEAKNESS)
    writer = "write_narrative" if state.narrative_source == "llm" else "fallback_narrative"
    for i in final_issues or []:
        add("guardrail_violation_in_report", writer, i.get("location", "-"),
            f"[{i['check']}] {i['message']}"[:200])
    for i in draft_issues or []:
        add("draft_violation_recovered", "write_narrative", i.get("location", "-"),
            f"[{i['check']}] {i['message']}"[:200])
    if llm_enabled and state.narrative_source == "fallback":
        add("narrative_fallback", "write_narrative", "-",
            f"template used after {state.narrative_attempts} attempt(s)")
    for r in state.tool_calls:
        if r.node == "investigate" and r.status not in ("ok", "no_data"):
            add("invalid_tool_request", "investigate", r.id, f"{r.tool}: {r.error_code}")
    return out


# Categories that are real failures of the delivered output (the rest are tracked, not failures).
OUTPUT_FAILURES = frozenset({"run_failed", "missed_anomaly", "missed_dq_issue", "false_positive",
                             "spurious_dq_issue", "decoy_fp", "severity_mismatch",
                             "attention_mismatch", "guardrail_violation_in_report"})


def is_root(f: Failure) -> bool:
    return f.category in OUTPUT_FAILURES and not f.cause.startswith("downstream")


def tally(failures: list[Failure]) -> dict[str, dict[str, int]]:
    """{node: {category: count}} sorted by total: root-cause output failures only
    (failures that are a consequence of another failure in the same run are not recounted)."""
    by_node: dict[str, Counter] = {}
    for f in failures:
        if is_root(f):
            by_node.setdefault(f.node, Counter())[f.category] += 1
    return {n: dict(c) for n, c in sorted(by_node.items(), key=lambda kv: -sum(kv[1].values()))}


def cause_tally(failures: list[Failure]) -> dict[str, int]:
    return dict(Counter(f.cause or "other" for f in failures if is_root(f)))
