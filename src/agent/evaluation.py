"""Small eval for weekly heart-rate summaries.

Each case lists *expected key facts* that come from how the synthetic week was designed
(baseline resting HR, injected events), not from our own stats tool, so the eval does not just
grade the tool against itself. A second metric, ``unsupported``, counts lines whose numbers
the number checker cannot match to the true facts (a faithfulness / hallucination proxy).
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path

from agent.guardrails.number_check import check_summary_numbers

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CASES = ROOT / "eval" / "cases" / "hr_week_cases.json"


@dataclass(frozen=True)
class Case:
    id: str
    description: str
    spec: dict
    expected: list[dict]


@dataclass
class CaseResult:
    case_id: str
    passed: int
    total: int
    unsupported: int
    failures: list[str] = field(default_factory=list)
    error: str | None = None  # set when the case could not be run (API failure)
    models: list[str] = field(default_factory=list)  # model that answered each LLM call

    @property
    def score(self) -> float:
        return self.passed / self.total if self.total else 0.0


def load_cases(path: Path = DEFAULT_CASES) -> list[Case]:
    return [Case(**c) for c in json.loads(path.read_text())]


def parse_summary(text: str) -> dict:
    def num(label: str) -> int | None:
        m = re.search(rf"^{label}:\s*(\d+)", text, re.MULTILINE)
        return int(m.group(1)) if m else None

    max_day = re.search(r"^Max HR:\s*\d+\s*bpm\s*\((\w+)\)", text, re.MULTILINE)
    flags = re.findall(r"^-\s*(HIGH_HR_EPISODE|LOW_HR_EPISODE|DATA_GAP)\s+on\s+(\w+)",
                       text, re.MULTILINE)
    note = re.search(r"^Note:.*not a diagnosis", text, re.MULTILINE | re.IGNORECASE)
    return {
        "resting_hr": num("Resting HR"),
        "average_hr": num("Average HR"),
        "max_hr": num("Max HR"),
        "max_hr_day": max_day.group(1) if max_day else None,
        "flags": [tuple(f) for f in flags],
        "disclaimer": bool(note),
    }


def _check(parsed: dict, exp: dict) -> bool:
    kind = exp["fact"]
    if kind in ("resting_hr", "max_hr"):
        v = parsed[kind]
        return v is not None and abs(v - exp["value"]) <= exp["tol"]
    if kind == "max_hr_below":
        return parsed["max_hr"] is not None and parsed["max_hr"] < exp["value"]
    if kind == "flag":
        return (exp["type"], exp["day"]) in parsed["flags"]
    if kind == "no_flag":
        return all(t != exp["type"] for t, _ in parsed["flags"])
    if kind == "disclaimer":
        return parsed["disclaimer"]
    raise ValueError(f"unknown expected fact: {kind}")


def describe(exp: dict) -> str:
    rest = {k: v for k, v in exp.items() if k != "fact"}
    return f"{exp['fact']} {rest}" if rest else exp["fact"]


def score_case(case: Case, summary: str, true_facts: dict) -> CaseResult:
    parsed = parse_summary(summary)
    failures = [describe(e) for e in case.expected if not _check(parsed, e)]
    return CaseResult(
        case_id=case.id,
        passed=len(case.expected) - len(failures),
        total=len(case.expected),
        unsupported=len(check_summary_numbers(summary, true_facts)),
        failures=failures,
    )


@dataclass
class ConditionReport:
    name: str
    results: list[CaseResult]
    llm_calls: int

    def models_used(self) -> str:
        """e.g. ``gemini-3.6-flash ×9, gemini-3.5-flash-lite ×1`` (LLM calls per model)."""
        counts: dict[str, int] = {}
        for r in self.results:
            for m in r.models:
                counts[m] = counts.get(m, 0) + 1
        return ", ".join(f"{m} ×{n}" for m, n in counts.items()) or "-"

    def row(self) -> str:
        a = aggregate(self.results)
        return (f"| {self.name} | {a['facts_passed']}/{a['facts_total']} "
                f"({a['fact_accuracy']:.0%}) | {a['cases_fully_correct']}/{a['cases_completed']} "
                f"| {a['unsupported_lines']} | {self.llm_calls} | {a['cases_errored']} "
                f"| {self.models_used()} |")


TABLE_HEADER = ("| Condition | Key facts correct | Cases fully correct "
                "| Unsupported-number lines | LLM calls | API errors | Models used |\n"
                "|---|---|---|---|---|---|---|")


def report_markdown(backend: str, reports: list[ConditionReport], settings: str = "") -> str:
    """Full report: summary table, then per-case detail (score, models, failures)."""
    lines = [f"Backend: `{backend}`" + (f" ({settings})" if settings else ""), "",
             TABLE_HEADER, *(r.row() for r in reports), "", "Per-case detail:"]
    for r in reports:
        for res in r.results:
            status = "API ERROR" if res.error else f"{res.passed}/{res.total} facts"
            models = ", ".join(dict.fromkeys(res.models)) or "-"
            line = f"- {r.name} / {res.case_id}: {status}; model(s): {models}"
            if res.failures:
                line += f"; failed: {'; '.join(res.failures)}"
            lines.append(line)
    return "\n".join(lines)


def run_condition(name: str, cases: list[Case], make_rows, make_llm, solve,
                  verbose: bool = False) -> ConditionReport:
    """Run ``solve(rows, llm) -> summary`` on every case with a fresh LLM client per case.

    ``make_rows(case)`` builds the synthetic week, so this module stays independent of sandbox/.
    """
    from agent.tools.hr_stats import build_facts

    results, calls = [], 0
    for i, case in enumerate(cases, 1):
        if verbose:
            print(f"{name}: case {i}/{len(cases)} ({case.id}) ...", end=" ", flush=True)
        rows = make_rows(case)
        llm = make_llm()
        try:
            summary = solve(rows, llm)
        except Exception as exc:  # e.g. the API stayed unavailable after all retries/fallbacks
            # Record and continue: one failed call should not throw away the whole run.
            msg = f"{type(exc).__name__}: {str(exc)[:120]}"
            results.append(CaseResult(case.id, 0, len(case.expected), 0,
                                      failures=[f"ERROR {msg}"], error=msg,
                                      models=[c.model or "?" for c in llm.calls]))
            calls += len(llm.calls)
            if verbose:
                print(f"API ERROR, case skipped ({msg})", flush=True)
            continue
        result = score_case(case, summary, build_facts(rows))
        result.models = [c.model or "?" for c in llm.calls]
        results.append(result)
        calls += len(llm.calls)
        if verbose:
            used = ", ".join(dict.fromkeys(result.models)) or "-"
            print(f"{result.passed}/{result.total} facts, {len(llm.calls)} LLM calls [{used}]",
                  flush=True)
    return ConditionReport(name, results, calls)


def aggregate(results: list[CaseResult]) -> dict:
    """Scores over the cases that actually ran; cases lost to API errors are counted separately."""
    done = [r for r in results if r.error is None]
    passed = sum(r.passed for r in done)
    total = sum(r.total for r in done)
    return {
        "facts_passed": passed,
        "facts_total": total,
        "fact_accuracy": passed / total if total else 0.0,
        "cases_fully_correct": sum(r.passed == r.total for r in done),
        "cases_completed": len(done),
        "cases_errored": len(results) - len(done),
        "unsupported_lines": sum(r.unsupported for r in done),
    }
