"""Resume a run at ``finalize``: record a named clinician's review decision (ADR 0009).

    python -m agent.review --run-dir reports/<run_id>
                           --decision accepted|accepted_with_edits|rejected
                           --reviewer "Name" [--edits edits.json] [--comments "..."]

``--edits`` is a JSON file with any of the narrative keys (summary / findings / questions), see
agent/report/narrative.py. The reviewer has final authority: edits are re-checked for schema and
forbidden terms, and problems are shown and logged as warnings, not blocked.
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import UTC, datetime
from pathlib import Path

from agent.audit import AuditLog
from agent.report.checks import run_checks
from agent.report.narrative import apply_narrative
from agent.report.render import render_markdown
from agent.state import AgentState, ReviewDecision, RunStatus


class ReviewError(RuntimeError):
    pass


def finalize(run_dir: Path, decision: str, reviewer: str, edits: dict | None = None,
             comments: str | None = None, now: datetime | None = None, *,
             history_sink=None, review_source: str = "clinician") -> tuple[dict, list[str]]:
    """Apply a review decision. Returns (final report, warnings).

    ``history_sink(report, review_source) -> list[str]`` is called for accepted weeks only
    (ADR 0013): it stores the week in long-term memory and the patient_history index. A sink
    failure never blocks the review: it becomes a warning and an audit event.
    """
    state_path, report_path = run_dir / "trace" / "state.json", run_dir / "report.json"
    if not state_path.exists() or not report_path.exists():
        raise ReviewError(f"{run_dir} is not a run awaiting review (missing report or state)")
    state = AgentState.from_checkpoint(state_path.read_text())
    if state.status != RunStatus.AWAITING_REVIEW:
        raise ReviewError(f"run status is {state.status.value!r}, not awaiting_review")
    review = ReviewDecision(reviewed_by=reviewer.strip(),
                            reviewed_at_utc=now or datetime.now(UTC), decision=decision,
                            edited_narrative=edits, comments=comments)  # validates reviewer name
    if decision == "accepted_with_edits" and not edits:
        raise ReviewError("accepted_with_edits needs --edits")
    if edits and decision != "accepted_with_edits":  # review C5: the record must say so
        raise ReviewError("edits given: use --decision accepted_with_edits")
    report = json.loads(report_path.read_text())
    checked = json.loads(json.dumps(state.report, default=str))
    if report != checked:  # review C2: sign only the report the guardrail passed
        raise ReviewError("report.json differs from the guardrail-checked report in "
                          "trace/state.json; do not edit report.json, pass changes with --edits")
    warnings: list[str] = []
    if edits:
        report = apply_narrative(report, edits)
        issues = run_checks(report, state.attention_level, state.notable_events,
                            knowledge=state.knowledge)
        warnings = [f"{i.check} at {i.location}: {i.message}" for i in issues
                    if i.check in ("schema", "forbidden_terms", "numbers")]
    report["status"] = "rejected" if decision == "rejected" else "reviewed"
    report["review"] = {"required": True, "reviewed_by": review.reviewed_by,
                        "reviewed_at_utc": review.reviewed_at_utc.strftime("%Y-%m-%dT%H:%M:%SZ"),
                        "decision": decision, "comments": comments}
    new_status = RunStatus.REJECTED if decision == "rejected" else RunStatus.REVIEWED
    report_path.write_text(json.dumps(report, indent=2) + "\n")
    (run_dir / "report.md").write_text(render_markdown(report))
    state = state.model_copy(update={"status": new_status, "review": review, "report": report,
                                     "narrative_source": "reviewer" if edits else
                                     state.narrative_source})
    state_path.write_text(state.to_checkpoint())
    audit = AuditLog(run_dir / "trace" / "audit.jsonl", run_id=state.config.run_id)
    audit.write("review_recorded", reviewed_by=review.reviewed_by, decision=decision,
                edited=bool(edits), warnings=warnings, review_source=review_source)
    if history_sink is not None and decision != "rejected":
        try:
            notes = history_sink(report, review_source)
            audit.write("history_recorded", review_source=review_source, notes=notes)
            warnings += [n for n in notes if n.startswith("warning:")]
        except Exception as exc:  # noqa: BLE001 - never block a clinician's decision
            warnings.append(f"history not stored ({type(exc).__name__}: {exc}); run "
                            "`python -m knowledge.history sync` after fixing the cause")
            audit.write("history_failed", error=f"{type(exc).__name__}: {exc}")
    return report, warnings


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="python -m agent.review")
    p.add_argument("--run-dir", required=True)
    p.add_argument("--decision", required=True,
                   choices=["accepted", "accepted_with_edits", "rejected"])
    p.add_argument("--reviewer", required=True, help="name of the reviewing clinician")
    p.add_argument("--edits", help="JSON file with narrative edits")
    p.add_argument("--comments")
    args = p.parse_args(argv)
    edits = json.loads(Path(args.edits).read_text()) if args.edits else None
    try:
        sink = None
        if args.decision != "rejected":
            from knowledge.history import make_history_sink

            sink = make_history_sink()
        report, warnings = finalize(Path(args.run_dir), args.decision, args.reviewer, edits,
                                    args.comments, history_sink=sink)
    except (ReviewError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    for w in warnings:
        print(f"warning (recorded, not blocking): {w}", file=sys.stderr)
    print(f"{report['status']}: {Path(args.run_dir) / 'report.md'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
