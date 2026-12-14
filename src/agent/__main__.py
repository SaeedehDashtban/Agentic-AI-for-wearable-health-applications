"""CLI: run one graph node on its own.

    python -m agent node <node> --patient SYN-0001 [--start 2026-03-02] [--local DIR]
                                [--from-state FILE] [--save-state FILE] [--verbose]

Without --from-state the earlier nodes run first (so the node has its inputs), but only the chosen
node's output is printed. With --from-state ONLY the chosen node runs, on a saved state.
Data source: the sandbox API from .env (TECHNOHEALTH_BASE_URL, docker compose up -d), or
--local DIR to read a generated cohort directly (no server).
Output is a summary of the node's outputs: never raw observation rows.
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

from agent.audit import AuditLog
from agent.graph import RunContext, node_specs, resolve, run_node, run_until
from agent.state import AgentState, RunConfig
from agent.tools import build_restricted_registry
from agent.tools.technohealth import HttpTechnohealthClient, LocalTechnohealthClient

OUTPUTS = Path("outputs/runs")


def summarize(node: str, state: AgentState) -> dict:
    """What a node produced, without raw patient rows."""
    if node == "load_patient_week":
        w = state.week
        if w is None:
            return {"status": state.status.value, "errors": state.errors}
        return {
            "status": state.status.value,
            "patient": w.patient.model_dump(),
            "rows_per_stream": {
                **{m: len(rows) for m, rows in w.observations.items()},
                "sleep_sessions": len(w.sleep), "doses": len(w.doses),
                "daily_summaries": len(w.daily), "coverage_rows": len(w.coverage),
            },
            "source_calls": w.source_calls,
            "tool_calls": [f"{r.id} {r.tool} {r.status} {r.result_items} items "
                           f"{r.duration_ms} ms" for r in state.tool_calls],
            "errors": state.errors,
        }
    if node == "assess_data_quality":
        return state.data_quality.model_dump(mode="json")
    if node == "analyze_cardio":
        return state.domain_results["heart_rate"].model_dump(mode="json")
    return {}


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="python -m agent")
    sub = p.add_subparsers(dest="cmd", required=True)
    names = [n for s in node_specs() for n in (s.name, *s.aliases)]
    n = sub.add_parser("node", help="run one node (see module docstring)")
    n.add_argument("node", choices=names)
    n.add_argument("--patient", default="SYN-0001")
    n.add_argument("--start", default="2026-03-02", help="window start date (UTC), 7 days")
    n.add_argument("--local", metavar="DIR", help="read a generated cohort directly (no API)")
    n.add_argument("--from-state", metavar="FILE", help="run ONLY this node on a saved state")
    n.add_argument("--save-state", metavar="FILE", help="save the full state after the node")
    n.add_argument("--verbose", action="store_true", help="show INFO logs (tool-call metadata)")
    args = p.parse_args(argv)

    logging.basicConfig(level=logging.INFO if args.verbose else logging.WARNING,
                        format="%(levelname)s %(name)s %(message)s")
    spec = resolve(args.node)
    if args.from_state:
        state = AgentState.model_validate_json(Path(args.from_state).read_text())
    else:
        start = datetime.fromisoformat(args.start).replace(tzinfo=UTC)
        run_id = f"run-{datetime.now(UTC):%Y%m%d-%H%M%S}-{args.patient}"
        state = AgentState(config=RunConfig(run_id=run_id, patient_id=args.patient,
                                            window_start=start,
                                            window_end=start + timedelta(days=7)))
    run_dir = OUTPUTS / state.config.run_id
    audit = AuditLog(run_dir / "audit.jsonl", run_id=state.config.run_id)
    client = LocalTechnohealthClient(args.local) if args.local else \
        HttpTechnohealthClient.from_env()
    ctx = RunContext(registry=build_restricted_registry(client, audit=audit), audit=audit)

    try:
        state = run_node(spec, state, ctx) if args.from_state else \
            run_until(spec.name, state, ctx)
    except Exception as exc:
        print(f"error: {type(exc).__name__}: {exc}", file=sys.stderr)
        if not args.local and "Technohealth" in type(exc).__name__ + str(exc):
            print("hint: start the sandbox (docker compose up -d) or use --local "
                  "data/synthetic/default", file=sys.stderr)
        return 1

    print(json.dumps({"node": spec.name, "run_id": state.config.run_id,
                      "output": summarize(spec.name, state)}, indent=2, default=str))
    save = Path(args.save_state) if args.save_state else run_dir / f"state_after_{spec.name}.json"
    save.parent.mkdir(parents=True, exist_ok=True)
    save.write_text(state.model_dump_json())  # full state incl. raw week: local, synthetic only
    print(f"\nstate saved: {save}\naudit log:   {run_dir / 'audit.jsonl'}", file=sys.stderr)
    return 0 if state.status.value != "failed" else 2


if __name__ == "__main__":
    raise SystemExit(main())
