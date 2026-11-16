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

    def row(self) -> str:
        a = aggregate(self.results)
        return (f"| {self.name} | {a['facts_passed']}/{a['facts_total']} "
                f"({a['fact_accuracy']:.0%}) | {a['cases_fully_correct']}/{len(self.results)} "
                f"| {a['unsupported_lines']} | {self.llm_calls} |")


TABLE_HEADER = ("| Condition | Key facts correct | Cases fully correct "
                "| Unsupported-number lines | LLM calls |\n|---|---|---|---|---|")


def run_condition(name: str, cases: list[Case], make_rows, make_llm, solve) -> ConditionReport:
    """Run ``solve(rows, llm) -> summary`` on every case with a fresh LLM client per case.

    ``make_rows(case)`` builds the synthetic week, so this module stays independent of sandbox/.
    """
    from agent.tools.hr_stats import build_facts

    results, calls = [], 0
    for case in cases:
        rows = make_rows(case)
        llm = make_llm()
        summary = solve(rows, llm)
        results.append(score_case(case, summary, build_facts(rows)))
        calls += len(llm.calls)
    return ConditionReport(name, results, calls)


def aggregate(results: list[CaseResult]) -> dict:
    passed = sum(r.passed for r in results)
    total = sum(r.total for r in results)
    return {
        "facts_passed": passed,
        "facts_total": total,
        "fact_accuracy": passed / total if total else 0.0,
        "cases_fully_correct": sum(r.passed == r.total for r in results),
        "unsupported_lines": sum(r.unsupported for r in results),
    }
