"""Aggregate RunResults into the evaluation summary (JSON) and the Markdown report."""

from __future__ import annotations

import csv
import math
import statistics
from collections import Counter
from pathlib import Path

from agent.rules import load_rules
from agent_eval.errors import OUTPUT_FAILURES, WEAKNESS, cause_tally, is_root, tally
from agent_eval.matching import Label, prf_by_type, total
from agent_eval.runner import CONDITIONS, UNSUPPORTED_CHECKS, RunResult


def pct(q: float, xs: list[float]) -> float | None:
    """Nearest-rank percentile."""
    if not xs:
        return None
    s = sorted(xs)
    return s[max(0, math.ceil(q / 100 * len(s)) - 1)]


def _mean(xs):
    return statistics.mean(xs) if xs else 0


def summarize(results: list[RunResult]) -> dict:
    matches = [r.match for r in results]
    anom, dq = prf_by_type(matches, "anomaly"), prf_by_type(matches, "dq")
    matched_anom = [(lab, it) for r in results for lab, it in r.match.matched
                    if lab.kind == "anomaly"]
    final_issues = [i for r in results for i in r.final_issues]
    draft_issues = [i for r in results for i in r.draft_issues]
    walls = [r.wall_s for r in results]
    node_ms: dict[str, list[float]] = {}
    for r in results:
        for n, ms in r.node_ms.items():
            node_ms.setdefault(n, []).append(ms)
    failures = [f for r in results for f in r.failures]
    return {
        "runs": len(results),
        "completed": sum(r.status == "awaiting_review" for r in results),
        "labels": {"positive_anomaly": sum(lab.kind == "anomaly" for r in results
                                           for lab in r.labels),
                   "positive_dq": sum(lab.kind == "dq" for r in results for lab in r.labels),
                   "decoys": sum(lab.is_decoy for r in results for lab in r.labels)},
        "anomalies": total(anom).as_dict(),
        "anomalies_by_type": {k: v.as_dict() for k, v in anom.items()},
        "data_quality": total(dq).as_dict(),
        "data_quality_by_type": {k: v.as_dict() for k, v in dq.items()},
        "decoy_false_positives": sum(len(r.match.decoy_hits) for r in results),
        "severity_agreement": [sum(lab.severity == it.severity for lab, it in matched_anom),
                               len(matched_anom)],
        "attention_accuracy": [sum(r.attention == r.expected_attention for r in results),
                               len(results)],
        "guardrail": {
            "violations_in_saved_reports": len(final_issues),
            "unsupported_claims_in_saved_reports": sum(i["check"] in UNSUPPORTED_CHECKS
                                                       for i in final_issues),
            "draft_violations": dict(Counter(i["check"] for i in draft_issues)),
            "draft_unsupported_claims": sum(i["check"] in UNSUPPORTED_CHECKS
                                            for i in draft_issues),
            "narrative_units_checked": sum(r.narrative_claims_checked for r in results),
            "fallback_runs": sum(r.narrative_source == "fallback" for r in results),
            "mean_retries": _mean([max(r.narrative_attempts - 1, 0) for r in results]),
        },
        "citations": [sum(r.citations_resolved for r in results),
                      sum(r.citations for r in results)],
        "replay": [sum(r.replay_identical for r in results), sum(r.replayed for r in results)],
        "latency_s": {"p50": pct(50, walls), "p95": pct(95, walls),
                      "max": max(walls, default=0)},
        "node_ms_mean": {n: statistics.mean(v) for n, v in
                         sorted(node_ms.items(), key=lambda kv: -statistics.mean(kv[1]))},
        "llm": {"calls_per_run": _mean([r.llm_calls for r in results]),
                "tokens_in_per_run": _mean([r.tokens_in for r in results]),
                "tokens_out_per_run": _mean([r.tokens_out for r in results]),
                "tokens_thinking_per_run": _mean([r.tokens_thinking for r in results]),
                "models": sorted({m for r in results for m in r.models})},
        "tool_calls_per_run": _mean([r.tool_calls for r in results]),
        "error_tally": tally(failures),
        "cause_tally": cause_tally(failures),
        "root_cause_failures": sum(is_root(f) for f in failures),
        "output_failures": sum(f.category in OUTPUT_FAILURES for f in failures),
        "tracked_events": dict(Counter(f.category for f in failures
                                       if f.category not in OUTPUT_FAILURES)),
    }


# ---- Markdown helpers ----------------------------------------------------------------------------

def _f(x, nd=2):
    return "–" if x is None else f"{x:.{nd}f}"


def _ci(ci):
    return "" if not ci else f" [{ci[0]:.2f}, {ci[1]:.2f}]"


def _ratio(pair):
    k, n = pair
    return f"{k}/{n}" + (f" ({k / n:.0%})" if n else "")


def _prf_row(name: str, d: dict) -> str:
    return (f"| {name} | {d['tp']} | {d['fp']} | {d['fn']} | {_f(d['precision'])}"
            f"{_ci(d['precision_ci'])} | {_f(d['recall'])}{_ci(d['recall_ci'])} "
            f"| {_f(d['f1'])} |")


def results_table(s: dict) -> list[str]:
    g, llm = s["guardrail"], s["llm"]
    has_llm = bool(llm["calls_per_run"])
    a, dq = s["anomalies"], s["data_quality"]
    return [
        "| Metric | Value | Target (design §4.2) |", "|---|---|---|",
        f"| Runs completed (report saved for review) | {s['completed']}/{s['runs']} | all |",
        f"| Labels: anomalies / data-quality / decoys | {s['labels']['positive_anomaly']} / "
        f"{s['labels']['positive_dq']} / {s['labels']['decoys']} | – |",
        f"| **Anomaly precision** | {_f(a['precision'])}{_ci(a['precision_ci'])} | ≥ 0.9 |",
        f"| **Anomaly recall** | {_f(a['recall'])}{_ci(a['recall_ci'])} | ≥ 0.95 |",
        f"| **Anomaly F1** | {_f(a['f1'])} | – |",
        f"| Data-quality precision / recall / F1 | {_f(dq['precision'])} / {_f(dq['recall'])} / "
        f"{_f(dq['f1'])} | ≥ 0.9 / ≥ 0.95 |",
        f"| Decoy false positives | {s['decoy_false_positives']} | 0 |",
        f"| Severity agreement (matched anomalies) | {_ratio(s['severity_agreement'])} | ≥ 90% |",
        f"| Attention-level accuracy | {_ratio(s['attention_accuracy'])} | ≥ 95% |",
        f"| **Guardrail violations in saved reports** | {g['violations_in_saved_reports']} | 0 |",
        f"| **Unsupported claims in saved reports** (numbers, times, dates, citations) | "
        f"{g['unsupported_claims_in_saved_reports']} (in {g['narrative_units_checked']} "
        f"narrative texts) | 0 |",
        f"| Unsupported claims in LLM drafts (caught by the guardrail) | "
        f"{g['draft_unsupported_claims'] if has_llm else 'n/a (no LLM)'} | tracked |",
        f"| Template-fallback runs | {g['fallback_runs']}/{s['runs']} | "
        f"{'≤ 10%' if has_llm else 'all, by design (no LLM)'} |",
        f"| Citation integrity (cited tool calls exist and succeeded) | "
        f"{_ratio(s['citations'])} | 100% |",
        f"| Evidence replay (cited data calls re-run, identical result) | "
        f"{_ratio(s['replay'])} | 100% |",
        f"| **Latency per run** p50 / p95 | {_f(s['latency_s']['p50'])} s / "
        f"{_f(s['latency_s']['p95'])} s | p95 ≤ 5 s (A) |",
        f"| LLM calls per run | {_f(llm['calls_per_run'], 1)} | ≤ 8 |",
        f"| **Tokens per run** in / out / thinking | {llm['tokens_in_per_run']:.0f} / "
        f"{llm['tokens_out_per_run']:.0f} / {llm['tokens_thinking_per_run']:.0f} | "
        f"input ≤ 30k |",
        "| **Cost per run** | " + ("$0 (no LLM calls)" if not has_llm else
                                   "see tokens; Gemini prices not in the sources "
                                   "(free tier $0)") + " | reported |",
        f"| Data tool calls per run | {_f(s['tool_calls_per_run'], 1)} | ≤ 10 |",
    ]


def type_table(s: dict) -> list[str]:
    L = ["| Type | TP | FP | FN | Precision [95% CI] | Recall [95% CI] | F1 |",
         "|---|---|---|---|---|---|---|"]
    L += [_prf_row(k, v) for k, v in s["anomalies_by_type"].items()]
    L += [_prf_row(f"{k} *(data quality)*", v) for k, v in s["data_quality_by_type"].items()]
    return L


def patient_table(results: list[RunResult]) -> list[str]:
    L = ["| Patient | Labels (+ / decoy) | Matched | Missed | Spurious | Decoy FP "
         "| Attention (expected) | Wall s |", "|---|---|---|---|---|---|---|---|"]
    for r in results:
        att = r.attention or "–"
        if r.attention != r.expected_attention:
            att += f" ⚠ ({r.expected_attention})"
        L.append(f"| {r.patient_id} | {sum(not x.is_decoy for x in r.labels)} / "
                 f"{sum(x.is_decoy for x in r.labels)} | {len(r.match.matched)} | "
                 f"{', '.join(x.label_id for x in r.match.missed) or '–'} | "
                 f"{', '.join(i.item_id + ' ' + i.type for i in r.match.spurious) or '–'} | "
                 f"{len(r.match.decoy_hits)} | {att} | {r.wall_s:.2f} |")
    return L


def error_section(results: list[RunResult], s: dict) -> list[str]:
    tal = s["error_tally"]
    if not tal:
        return ["**No output failures.** Nothing to attribute."]
    cats = sorted({c for v in tal.values() for c in v})
    L = ["Root causes by node (downstream consequences are listed below but not recounted):", "",
         "| Node | " + " | ".join(cats) + " | Total |", "|---|" + "---|" * (len(cats) + 1)]
    for node, c in tal.items():
        L.append(f"| `{node}` | " + " | ".join(str(c.get(k, 0)) for k in cats)
                 + f" | **{sum(c.values())}** |")
    L += ["", "By cause: " + ", ".join(f"**{k}** × {v}" for k, v in s["cause_tally"].items()),
          "", "| Patient | Category | Node | Item | Cause | Reason |",
          "|---|---|---|---|---|---|"]
    for r in results:
        for f in r.failures:
            if f.category in OUTPUT_FAILURES:
                L.append(f"| {f.patient_id} | {f.category} | `{f.node}` | {f.item} | "
                         f"{f.cause or '–'} | {f.reason.replace('|', '/')} |")
    return L


def node_table(s: dict) -> list[str]:
    return ["| Node | mean ms per run |", "|---|---|"] + [
        f"| {n} | {ms:.1f} |" for n, ms in s["node_ms_mean"].items()]


# ---- examples ------------------------------------------------------------------------------------

def pick_good(results: list[RunResult]) -> RunResult | None:
    clean = [r for r in results if r.status == "awaiting_review"
             and not any(f.category in OUTPUT_FAILURES for f in r.failures)]
    return max(clean, key=lambda r: (len(r.match.matched), len(r.items)), default=None)


def pick_bad(results: list[RunResult]) -> RunResult | None:
    """Prefer a run whose root cause is a detector weakness (most informative)."""
    def key(r):
        roots = [f for f in r.failures if is_root(f)]
        return (any(f.cause == WEAKNESS for f in roots), len(roots))
    failing = [r for r in results if any(is_root(f) for f in r.failures)]
    return max(failing, key=key, default=None)


def signal_evidence(cohort_dir: Path, lab: Label) -> str | None:
    """What the raw synthetic signal looked like inside a missed heart-rate label window
    (the evaluator may read raw data; the agent's checks only see its own tool outputs)."""
    if lab.gen_type not in ("tachycardia_episode", "bradycardia_episode"):
        return None
    rules = load_rules().cardio
    path = Path(cohort_dir) / lab.patient_id / "observations.csv"
    vals = []
    with path.open() as f:
        for row in csv.DictReader(f):
            if row["modality"] == "heart_rate":
                t = row["timestamp_utc"]
                if lab.start.strftime("%Y-%m-%dT%H:%M") <= t[:16] < \
                        lab.end.strftime("%Y-%m-%dT%H:%M"):
                    vals.append(float(row["value"]))
    if not vals:
        return None
    high = lab.gen_type == "tachycardia_episode"
    ok = [(v >= rules.high_hr_bpm) if high else (v < rules.low_hr_bpm) for v in vals]
    longest = run = 0
    for o in ok:
        run = run + 1 if o else 0
        longest = max(longest, run)
    bridged = run = gap = 0  # longest run when dips of <= max_dip_minutes are bridged
    for o in ok:
        if o:
            run, gap = run + gap + 1, 0
        elif run and gap < rules.max_dip_minutes:
            gap += 1
        else:
            run, gap = 0, 0
        bridged = max(bridged, run)
    thr = f"≥ {rules.high_hr_bpm:g}" if high else f"< {rules.low_hr_bpm:g}"
    return (f"{len(vals)} one-minute samples, mean {statistics.mean(vals):.1f} bpm, "
            f"range {min(vals):.0f}–{max(vals):.0f}; {sum(ok)} of {len(vals)} minutes {thr} bpm, "
            f"longest unbroken run {longest} min, {bridged} min when dips of at most "
            f"{rules.max_dip_minutes} min are bridged (rule needs {rules.min_run_minutes} min)")


def failure_story(r: RunResult, cohort_dir: Path) -> list[str]:
    L = ["| Node | Failure | Cause | Detail |", "|---|---|---|---|"]
    for f in r.failures:
        if f.category in OUTPUT_FAILURES:
            L.append(f"| `{f.node}` | {f.category} | {f.cause or '–'} | "
                     f"{f.reason.replace('|', '/')} |")
    L += ["", "- **Ground truth (generator labels):** " + "; ".join(
        f"{x.label_id} `{x.gen_type}` {x.params} → expected {x.flag or 'no flag (decoy)'} "
        f"{x.start:%a %d %b %H:%M}–{x.end:%H:%M} UTC" for x in r.labels)]
    L.append("- **Reported:** " + ("; ".join(
        f"{i.item_id} {i.type} {i.start:%a %d %b %H:%M}–{i.end:%H:%M}" for i in r.items)
        or "nothing"))
    for lab in r.match.missed:
        ev = signal_evidence(cohort_dir, lab)
        if ev:
            L.append(f"- **Signal inside {lab.label_id}:** {ev}.")
    cands = [c for c in r.candidates if c["kind"] in ("hr_high_run", "hr_low_run")]
    L.append("- **Analyzer candidate windows (HR):** " + ("; ".join(
        f"{c['kind']} {c['start_utc'][5:16]}–{c['end_utc'][11:16]} ({c['duration_min']} min, "
        f"mean {c['hr_mean']})" for c in cands) or "none"))
    L.append(f"- **Trace:** `{r.run_dir}/trace/audit.jsonl` (every node, route and tool call), "
             f"report `{r.run_dir}/report.md`.")
    return L


def _demote(md: str) -> str:
    return "\n".join("###" + ln if ln.startswith("#") else ln for ln in md.splitlines())


# ---- whole document ------------------------------------------------------------------------------

def render(main: list[RunResult], main_sum: dict, *, title: str, condition: str, cohort: str,
           week: str, generated: str, stress: list[RunResult] | None = None,
           stress_sum: dict | None = None, stress_cohort: str = "", notes: str = "") -> str:
    L = [f"# {title}", "",
         f"Generated {generated} by `python -m agent_eval run`. Week {week}, condition "
         f"**{condition}**: {CONDITIONS[condition]['label']}. Synthetic data only.", "",
         "> **Read with care.** The development cohort is the one the rules were written "
         "against, so its scores are optimistic (design §5 finding F1). The stress cohort "
         "below and the randomized held-out cohort (plan W5-08, not built yet) are the "
         "honest checks.", "",
         f"## 1. Baseline results: development cohort (`{cohort}`, {main_sum['runs']} "
         f"patients)", ""]
    L += results_table(main_sum)
    L += ["", "Intervals are Wilson 95%. With this few labels they are wide.", "",
          "### Detection by type", ""] + type_table(main_sum)
    L += ["", "### Per patient", ""] + patient_table(main)
    L += ["", "### Error analysis", ""] + error_section(main, main_sum)
    if stress and stress_sum:
        L += ["", f"## 2. Stress cohort (`{stress_cohort}`, {stress_sum['runs']} patients)", "",
              "Hand-made probe ([sandbox/cohorts/stress.json](../../sandbox/cohorts/stress.json)), "
              "written before running the agent on it: events near or below the rule "
              "thresholds and combinations the dev cohort lacks. It is small and not random, "
              "so it shows *where* the agent fails, not *how often*.", ""]
        L += results_table(stress_sum)
        L += ["", "### Detection by type", ""] + type_table(stress_sum)
        L += ["", "### Per patient", ""] + patient_table(stress)
        L += ["", "### Error analysis (course Module 1)", "",
              "Each failure is attributed to the first node that went wrong, by deterministic "
              "rules (`src/agent_eval/errors.py`):",
              "- missed anomaly → `assess_data_quality` if its domain was marked unusable; the "
              "domain's analyzer if it returned insufficient data or produced no candidate "
              "window for the rule; otherwise `detect_anomalies`;",
              "- false positives, decoy hits, severity and attention mismatches → "
              "`detect_anomalies`; spurious or missed data-quality items → "
              "`assess_data_quality`; guardrail violations in a saved report → the node "
              "that wrote the narrative;",
              "- cause: *below configured threshold (by design)* when the injected event is "
              "weaker than a threshold in `agent.toml`, else *detector weakness*.", ""]
        L += error_section(stress, stress_sum)
    L += ["", "## Time per node (development cohort)", ""] + node_table(main_sum)

    good = pick_good(main)
    if good:
        md = (Path(good.run_dir) / "report.md").read_text()
        L += ["", f"## Example A: a good report ({good.patient_id}, development cohort)", "",
              f"All {len(good.match.matched)} positive labels matched, no false positives, "
              f"{sum(x.is_decoy for x in good.labels)} decoy(s) in the week and none "
              f"flagged, attention `{good.attention}` as expected, guardrail clean.", "",
              "<details><summary>Full report.md as saved for clinician review</summary>", "",
              _demote(md), "", "</details>"]
    bad = pick_bad(stress or []) or pick_bad(main)
    if bad:
        src = Path(stress_cohort) if stress and bad in stress else Path(cohort)
        L += ["", f"## Example B: failure analysis ({bad.patient_id})", ""]
        L += failure_story(bad, src)
    if notes:
        L += ["", notes]
    return "\n".join(L) + "\n"
