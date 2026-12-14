"""Run Module 2 comparison: no reflection vs self-reflection vs external-feedback reflection.

Usage (from the repo root):
    python tutorials/02_m2_reflection/run_m2.py                  # offline, simulated LLM
    python tutorials/02_m2_reflection/run_m2.py --llm gemini     # real Gemini API (free tier)

    # Clean experiment: one pinned model for every call, no fallback to other models
    python tutorials/02_m2_reflection/run_m2.py --llm gemini --no-fallback
    python tutorials/02_m2_reflection/run_m2.py --llm gemini --no-fallback \
        --model gemini-3.5-flash-lite
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT), str(HERE)]

import m2_reflection as m2  # noqa: E402
from agent.config import GEMINI_MODEL, TUTORIAL_CALL_DELAY_S  # noqa: E402
from agent.evaluation import load_cases, report_markdown, run_condition  # noqa: E402
from agent.llm import get_llm  # noqa: E402
from m1_workflows import decomposed_workflow, direct_generation  # noqa: E402
from sandbox.simulated_llm import simulated_llm  # noqa: E402
from sandbox.synthetic_hr import generate_week, spec_from_dict  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--llm", default="mock", choices=["mock", "gemini"])
    parser.add_argument("--model", help=f"Gemini model (default: {GEMINI_MODEL} from config)")
    parser.add_argument("--no-fallback", action="store_true",
                        help="pin the model: never switch to another model mid-run")
    args = parser.parse_args()

    model = args.model or GEMINI_MODEL
    settings = "" if args.llm == "mock" else (
        f"model {model}, fallback {'off (pinned)' if args.no_fallback else 'on'}")
    cases = load_cases()
    rows_for = lambda case: generate_week(spec_from_dict(case.spec))  # noqa: E731
    make_llm = lambda: get_llm(args.llm, mock_responder=simulated_llm,  # noqa: E731
                                min_interval_s=TUTORIAL_CALL_DELAY_S,
                                model=args.model, fallback=not args.no_fallback)

    conditions = [
        ("(a) direct", lambda rows, llm: direct_generation(rows, llm).summary),
        ("(a) direct + self-reflection", m2.direct_then_self),
        ("(a) direct + external feedback", m2.direct_then_external),
        ("(b) workflow", lambda rows, llm: decomposed_workflow(rows, llm).summary),
        ("(b) workflow + self-reflection", m2.workflow_then_self),
        ("(b) workflow + external feedback", m2.workflow_then_external),
    ]
    if settings:
        print(f"Running with {settings}\n", flush=True)
    reports = [run_condition(name, cases, rows_for, make_llm, fn, verbose=args.llm != "mock")
               for name, fn in conditions]

    report = report_markdown(args.llm, reports, settings)
    print(report)
    suffix = f"_{model}_pinned" if args.llm != "mock" and args.no_fallback else ""
    out = ROOT / "eval" / "reports" / f"m2_{args.llm}{suffix}.md"
    out.write_text(f"# Module 2 results\n\n{report}\n")
    print(f"\nSaved to {out.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
