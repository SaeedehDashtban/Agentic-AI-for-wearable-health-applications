"""Run the full agent graph for one patient-week and save the report + trace.

    python -m agent.run --patient P001 --week 2026-W10 --out reports/
        [--llm mock|gemini|off] [--local DIR] [--config agent.toml] [--no-investigate] [--verbose]

Patient ids: P001, 1 and SYN-0001 all mean the synthetic patient SYN-0001.
Week: ISO week (2026-W10 = Mon 2 Mar .. Sun 8 Mar 2026, UTC).
Output (per run): <out>/<run_id>/report.json, report.md, run_summary.json and
trace/{audit.jsonl, llm_calls.jsonl, state.json}. On failure no report is written, but the trace
and run_summary.json are, and the exit code is 2.
Graceful failure: API down -> clean failure with a hint (exit 2); LLM down or missing key -> the
run continues with the deterministic template narrative (exit 0, with a warning); a bug inside a
node -> the run stops cleanly, trace and summary saved, traceback in the audit log (exit 3).
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from datetime import UTC, date, datetime, timedelta
from pathlib import Path


def normalize_patient(raw: str) -> str:
    """'P001', '1', 'SYN-0001' -> 'SYN-0001'. Anything else passes through (scope_gate rejects)."""
    m = re.fullmatch(r"(?:SYN-|P)?0*(\d{1,4})", raw.strip(), re.I)
    return f"SYN-{int(m.group(1)):04d}" if m else raw


def parse_week(raw: str) -> datetime:
    """'2026-W10' (ISO week) or '2026-03-02' (a Monday) -> window start at 00:00 UTC."""
    m = re.fullmatch(r"(\d{4})-W(\d{1,2})", raw.strip(), re.I)
    if m:
        d = date.fromisocalendar(int(m.group(1)), int(m.group(2)), 1)
    else:
        d = date.fromisoformat(raw)
    return datetime(d.year, d.month, d.day, tzinfo=UTC)


def build_llm(choice: str, warn):
    """Returns (llm or None, label). Any problem -> None (deterministic run) with a warning."""
    from agent import config
    from agent.llm import LLMError, get_llm
    from sandbox.simulated_llm import simulated_agent_llm

    if choice == "off":
        return None, "off"
    try:
        llm = get_llm(choice, mock_responder=simulated_agent_llm,
                      min_interval_s=config.LLM_MIN_CALL_INTERVAL_S if choice == "gemini" else 0)
        return llm, choice
    except LLMError as exc:
        warn(f"LLM '{choice}' unavailable ({exc}); continuing with the deterministic template "
             f"narrative")
        return None, f"{choice} (unavailable)"


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="python -m agent.run", description=__doc__.split("\n")[0])
    p.add_argument("--patient", required=True, help="P001 / 1 / SYN-0001")
    p.add_argument("--week", required=True, help="ISO week, e.g. 2026-W10")
    p.add_argument("--out", default="reports", help="output directory (default: reports/)")
    p.add_argument("--llm", choices=["mock", "gemini", "off"],
                   help="default: [llm].provider in the config (env LLM_PROVIDER)")
    p.add_argument("--local", metavar="DIR", help="read a generated cohort directly (no API)")
    p.add_argument("--config", help="path to an agent.toml (default: src/agent/agent.toml)")
    p.add_argument("--no-investigate", action="store_true", help="skip the tool-use step")
    p.add_argument("--mode", choices=["p1", "p2"],
                   help="p1 = Prototype 1 graph; p2 = + relations and cited background from the "
                        "knowledge base (ADR 0021). Default: [agent] mode (env AGENT_MODE)")
    p.add_argument("--requested-by", metavar="NAME",
                   help="who asked for this run; recorded in the audit (asserted, not "
                        "authenticated; ADR 0016)")
    p.add_argument("--no-trace-view", action="store_true",
                   help="do not write trace/trace.html and trace/trace.md")
    p.add_argument("--verbose", action="store_true")
    args = p.parse_args(argv)

    if args.config:  # must be set before agent modules read their configuration
        os.environ["AGENT_CONFIG"] = str(Path(args.config).resolve())
    import logging

    from agent import config
    from agent.audit import AuditLog
    from agent.graph import RunContext, run_week, save_trace
    from agent.rules import load_rules
    from agent.state import AgentState, RunConfig
    from agent.tools import build_restricted_registry
    from agent.tools.technohealth import HttpTechnohealthClient, LocalTechnohealthClient

    logging.basicConfig(level=logging.INFO if args.verbose else logging.WARNING,
                        format="%(levelname)s %(name)s %(message)s")
    warnings: list[str] = []

    def warn(msg: str) -> None:
        warnings.append(msg)
        print(f"warning: {msg}", file=sys.stderr)

    patient = normalize_patient(args.patient)
    try:
        start = parse_week(args.week)
    except ValueError as exc:
        print(f"error: bad --week {args.week!r}: {exc}", file=sys.stderr)
        return 2
    run_id = f"run-{datetime.now(UTC):%Y%m%d-%H%M%S}-{patient}-{start:%G-W%V}"
    run_dir = Path(args.out) / run_id
    audit = AuditLog(run_dir / "trace" / "audit.jsonl", run_id=run_id)
    llm, llm_label = build_llm(args.llm or config.LLM_PROVIDER, warn)
    client = LocalTechnohealthClient(args.local) if args.local else \
        HttpTechnohealthClient.from_env()
    mode = args.mode or config.MODE
    registry = build_restricted_registry(client, audit=audit)
    registry.requested_by_user = args.requested_by
    if mode == "p2":
        from knowledge.services import build_knowledge_services

        # retrieval events are audited by the registry, in the run's audit log (review R3)
        registry.knowledge = build_knowledge_services()
        if not registry.knowledge.available:
            warn(f"knowledge base unavailable, continuing without references: "
                 f"{registry.knowledge.reason}")
    from agent.tracing import RunTracer

    tracer = RunTracer(run_dir / "trace" / "spans.jsonl")  # ADR 0014: one trace per run
    ctx = RunContext(registry=registry, audit=audit, rules=load_rules(), llm=llm,
                     run_dir=run_dir, investigate=not args.no_investigate, mode=mode,
                     tracer=tracer)
    state = AgentState(config=RunConfig(
        run_id=run_id, patient_id=patient, window_start=start,
        window_end=start + timedelta(days=7), llm_enabled=llm is not None,
        max_tool_calls=config.MAX_TOOL_CALLS,
        max_narrative_attempts=config.MAX_NARRATIVE_ATTEMPTS))
    audit.write("run_started", patient_id=patient, week=args.week, llm=llm_label, mode=mode,
                requested_by=args.requested_by,
                config=config.load_config()["_path"], model=config.GEMINI_MODEL,
                temperature=config.LLM_TEMPERATURE)
    print(f"Running {patient} {start:%G-W%V} ({start:%Y-%m-%d}..) llm={llm_label} "
          f"source={'local ' + args.local if args.local else 'API'} -> {run_dir}",
          file=sys.stderr)

    state = run_week(state, ctx)
    tracer.shutdown()
    if ctx.llm_down:
        warn("the LLM failed during the run; the deterministic template narrative was used "
             "where needed (see trace/audit.jsonl)")
    save_trace(state, ctx)
    summary = {
        "run_id": run_id, "patient_id": patient, "week": f"{start:%G-W%V}", "mode": mode,
        "status": state.status.value, "attention_level": state.attention_level,
        "anomalies": [f"{a.anomaly_id} {a.type} {a.severity}" for a in state.anomalies],
        "data_quality_issues": [f"{i.issue_id} {i.type}" for i in
                                (state.data_quality.issues if state.data_quality else [])],
        "narrative_source": state.narrative_source,
        "narrative_attempts": state.narrative_attempts,
        "llm": llm_label, "llm_models": sorted(set(state.llm_models_used)),
        "tool_calls": len(state.tool_calls), "errors": state.errors, "warnings": warnings,
        "files": {"report_json": str(run_dir / "report.json") if state.report else None,
                  "report_md": str(run_dir / "report.md") if state.report else None,
                  "trace": str(run_dir / "trace")},
    }
    run_dir.mkdir(parents=True, exist_ok=True)
    (run_dir / "run_summary.json").write_text(json.dumps(summary, indent=2) + "\n")
    if not args.no_trace_view:
        from agent.trace_view import write_views

        try:
            views = write_views(run_dir)
            summary["files"]["trace_view"] = str(views["html"])
            (run_dir / "run_summary.json").write_text(json.dumps(summary, indent=2) + "\n")
        except Exception as exc:  # noqa: BLE001 - the viewer must never fail a run
            warn(f"trace viewer not written ({type(exc).__name__}: {exc})")
    print(json.dumps(summary, indent=2))
    if state.status.value == "failed":
        print("\nRun FAILED: " + "; ".join(state.errors), file=sys.stderr)
        if any(": crashed (" in e for e in state.errors):  # a bug, not bad input (review C3)
            print("This is a bug in the agent; the traceback is in trace/audit.jsonl "
                  "(event node_crashed).", file=sys.stderr)
            return 3
        if any("profile unavailable" in e for e in state.errors) and not args.local:
            print(f"hint: is the sandbox API running at {client.http.base_url}? "
                  f"(docker compose up -d) or use --local data/synthetic/default",
                  file=sys.stderr)
        return 2
    print(f"\nReport awaiting review: {run_dir / 'report.md'}\n"
          f"Review with: python -m agent.review --run-dir {run_dir} --decision accepted "
          f"--reviewer \"<name>\"", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
