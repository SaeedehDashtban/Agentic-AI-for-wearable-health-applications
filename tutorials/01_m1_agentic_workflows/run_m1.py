"""Run Module 1 comparison: direct generation vs decomposed workflow on the 5 eval cases.

Usage (from the repo root):
    python tutorials/01_m1_agentic_workflows/run_m1.py            # offline, simulated LLM
    python tutorials/01_m1_agentic_workflows/run_m1.py --llm anthropic   # real model (costs money)
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT), str(HERE)]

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

    reports = [
        run_condition("(a) direct generation", cases, rows_for, make_llm,
                      lambda rows, llm: direct_generation(rows, llm).summary),
        run_condition("(b) decomposed workflow", cases, rows_for, make_llm,
                      lambda rows, llm: decomposed_workflow(rows, llm).summary),
    ]

    lines = [f"Backend: `{args.llm}`", "", TABLE_HEADER, *(r.row() for r in reports), "",
             "Per-case failures:"]
    for r in reports:
        for res in r.results:
            if res.failures:
                lines.append(f"- {r.name} / {res.case_id}: {'; '.join(res.failures)}")
    report = "\n".join(lines)
    print(report)
    out = ROOT / "eval" / "reports" / f"m1_{args.llm}.md"
    out.write_text(f"# Module 1 results\n\n{report}\n")
    print(f"\nSaved to {out.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
