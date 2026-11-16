"""Run Module 2 comparison: no reflection vs self-reflection vs external-feedback reflection.

Usage (from the repo root):
    python tutorials/02_m2_reflection/run_m2.py                 # offline, simulated LLM
    python tutorials/02_m2_reflection/run_m2.py --llm anthropic   # real model (costs money)
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT), str(HERE)]

import m2_reflection as m2  # noqa: E402
from agent.evaluation import TABLE_HEADER, load_cases, run_condition  # noqa: E402
from agent.llm import get_llm  # noqa: E402
from m1_workflows import decomposed_workflow, direct_generation  # noqa: E402
from sandbox.simulated_llm import simulated_llm  # noqa: E402
from sandbox.synthetic_hr import generate_week, spec_from_dict  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--llm", default="mock", choices=["mock", "anthropic"])
    args = parser.parse_args()

    cases = load_cases()
    rows_for = lambda case: generate_week(spec_from_dict(case.spec))  # noqa: E731
    make_llm = lambda: get_llm(args.llm, mock_responder=simulated_llm)  # noqa: E731

    conditions = [
        ("(a) direct", lambda rows, llm: direct_generation(rows, llm).summary),
        ("(a) direct + self-reflection", m2.direct_then_self),
        ("(a) direct + external feedback", m2.direct_then_external),
        ("(b) workflow", lambda rows, llm: decomposed_workflow(rows, llm).summary),
        ("(b) workflow + self-reflection", m2.workflow_then_self),
        ("(b) workflow + external feedback", m2.workflow_then_external),
    ]
    reports = [run_condition(name, cases, rows_for, make_llm, fn) for name, fn in conditions]

    lines = [f"Backend: `{args.llm}`", "", TABLE_HEADER, *(r.row() for r in reports), "",
             "Per-case failures:"]
    for r in reports:
        for res in r.results:
            if res.failures:
                lines.append(f"- {r.name} / {res.case_id}: {'; '.join(res.failures)}")
    report = "\n".join(lines)
    print(report)
    out = ROOT / "eval" / "reports" / f"m2_{args.llm}.md"
    out.write_text(f"# Module 2 results\n\n{report}\n")
    print(f"\nSaved to {out.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
