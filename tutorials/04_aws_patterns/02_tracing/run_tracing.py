"""Demo: trace three runs of the weekly-summary workflow and print each trace as a waterfall.

    python tutorials/04_aws_patterns/02_tracing/run_tracing.py [--out spans.jsonl] [--console]
    python tutorials/04_aws_patterns/02_tracing/run_tracing.py --llm gemini   # real model

Runs: (1) a good run, (2) an LLM draft with a wrong number (the guardrail span records it),
(3) a run whose `analyze` step fails (ERROR spans). Synthetic data; mock LLM by default.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import tempfile
from pathlib import Path

sys.path[:0] = [str(Path(__file__).resolve().parents[3] / "src"),
                str(Path(__file__).resolve().parents[3])]

from opentelemetry.sdk.trace.export import ConsoleSpanExporter  # noqa: E402
from tracing import JsonlSpanExporter, StepFailed, make_tracer, run_week_traced, waterfall  # noqa: E402

from agent.llm import MockLLM, get_llm  # noqa: E402
from agent.prompts.hr_summary import render_summary  # noqa: E402
from sandbox.synthetic_hr import Event, WeekSpec, generate_week  # noqa: E402

ROWS = generate_week(WeekSpec(seed=4, events=(Event("high_hr", 2, 10, 40, 150),
                                              Event("gap", 5, 0, 600))))


def facts_from_prompt(prompt: str) -> dict:
    return json.loads(prompt.split("FACTS = ", 1)[1])


def good_llm(prompt: str) -> str:
    return render_summary(facts_from_prompt(prompt))


def sloppy_llm(prompt: str) -> str:
    """Gets the maximum heart rate wrong, as real models sometimes do."""
    return re.sub(r"Max HR: \d+", "Max HR: 118", good_llm(prompt))


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", type=Path, help="JSONL file for spans (default: a temp file)")
    ap.add_argument("--console", action="store_true", help="also print raw OTel spans")
    ap.add_argument("--llm", choices=["mock", "gemini"], default="mock")
    args = ap.parse_args(argv)

    out = args.out or Path(tempfile.mkdtemp()) / "spans.jsonl"
    exporters = [JsonlSpanExporter(out)] + ([ConsoleSpanExporter()] if args.console else [])
    provider, tracer = make_tracer(*exporters)

    runs = [("run-good", get_llm("gemini") if args.llm == "gemini" else MockLLM(good_llm), None),
            ("run-sloppy", MockLLM(sloppy_llm), None),
            ("run-failing", MockLLM(good_llm), "analyze")]
    for run_id, llm, fail_step in runs:
        try:
            run_week_traced(ROWS, llm, tracer, patient_id="SYN-T01", run_id=run_id,
                            fail_step=fail_step)
        except StepFailed as exc:
            print(f"[{run_id}] failed as intended: {exc}")
    provider.shutdown()

    spans = [json.loads(line) for line in out.read_text().splitlines()]
    for trace_id in dict.fromkeys(s["trace_id"] for s in spans):
        trace = [s for s in spans if s["trace_id"] == trace_id]
        root = next(s for s in trace if s["parent_id"] is None)
        print(f"\ntrace {trace_id[:12]}…  run={root['attributes']['run.id']}  "
              f"status={root['attributes']['run.status']}")
        print(waterfall(trace))
    print(f"\n{len(spans)} spans written to {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
