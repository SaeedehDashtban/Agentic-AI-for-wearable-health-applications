"""python -m agent_eval run [--cohort data/synthetic/default]
        [--stress-cohort data/synthetic/stress]
        [--condition A|B|C|S] [--week 2026-W10] [--out eval/reports/prototype1.md]
        [--runs-dir eval/runs] [--patients ...] [--model gemini-...] [--mode p1|p2]

Runs the full agent on every patient of a generated cohort, compares the reports with the
generator's labels and writes <out>.md and <out>.json (the JSON is the machine-readable baseline
that later prototypes are compared against). Hand-written interpretation is kept in
<out stem>.notes.md and appended to the report.
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import UTC, datetime
from pathlib import Path

from agent.run import parse_week
from agent.tools.technohealth import LocalTechnohealthClient
from agent_eval.report import render, summarize
from agent_eval.runner import CONDITIONS, RunResult, run_patient


def evaluate(cohort: Path, condition: str, start, runs_dir: Path, patients=None,
             model=None, mode: str = "p1", knowledge=None) -> list[RunResult]:
    client = LocalTechnohealthClient(str(cohort))
    out = []
    for pid in patients or client.list_patients():
        res = run_patient(pid, start, client, condition, cohort, runs_dir, model, mode,
                          knowledge)
        print(f"  {pid}: {res.status}, matched {len(res.match.matched)}, missed "
              f"{len(res.match.missed)}, spurious {len(res.match.spurious)}, "
              f"{res.wall_s:.2f}s", file=sys.stderr)
        out.append(res)
    return out


def _check(cohort: Path) -> bool:
    if (cohort / "manifest.json").exists():
        return True
    print(f"error: no generated cohort at {cohort} (python -m sandbox.generator --cohort "
          f"sandbox/cohorts/<name>.json)", file=sys.stderr)
    return False


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="python -m agent_eval")
    sub = p.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run", help="evaluate one condition")
    r.add_argument("--cohort", default="data/synthetic/default")
    r.add_argument("--stress-cohort", default="data/synthetic/stress",
                   help="optional second cohort for error analysis ('' to skip)")
    r.add_argument("--condition", choices=sorted(CONDITIONS), default="A")
    r.add_argument("--week", default="2026-W10")
    r.add_argument("--out", default="eval/reports/prototype1.md")
    r.add_argument("--runs-dir", default="eval/runs")
    r.add_argument("--patients", nargs="*")
    r.add_argument("--model", help="pinned Gemini model for B/C (default: config)")
    r.add_argument("--title", default="Prototype 1 evaluation (baseline)")
    r.add_argument("--mode", choices=["p1", "p2"], default="p1",
                   help="graph to evaluate (ADR 0021); p2 needs the knowledge base index")
    rv = sub.add_parser("retrieval", help="retrieval eval on the KB test set (recall@k, MRR)")
    rv.add_argument("--set", default="eval/kb/retrieval_set.json")
    rv.add_argument("--out", default="eval/reports/prototype2_runs/retrieval.json")
    cp = sub.add_parser("compare", help="P1 vs P2 end-to-end comparison and ablations")
    cp.add_argument("--part", choices=["A", "B", "repeats"])
    cp.add_argument("--render", action="store_true", help="write eval/reports/prototype2.md")
    args = p.parse_args(argv)
    if args.cmd == "retrieval":
        from agent_eval.retrieval_eval import evaluate as retrieval_eval
        from knowledge.services import build_knowledge_services

        svc = build_knowledge_services()
        if not svc.available:
            print(f"error: knowledge base unavailable: {svc.reason}", file=sys.stderr)
            return 2
        results, summary = retrieval_eval(Path(args.set), svc)
        Path(args.out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out).write_text(json.dumps({"summary": summary, "questions": [
            r.__dict__ for r in results]}, indent=1, default=str) + "\n")
        o = summary["overall"]
        print(f"recall@1 {o['recall@1']} @3 {o['recall@3']} @5 {o['recall@5']} "
              f"@10 {o['recall@10']} MRR {o['mrr']}; checks {summary['checks']}; wrote {args.out}")
        return 0
    if args.cmd == "compare":
        from agent_eval.compare import render as render_p2
        from agent_eval.compare import run_part

        if args.part:
            print(f"wrote {run_part(args.part, echo=lambda m: print(m, file=sys.stderr))}")
        if args.render:
            print(f"wrote {render_p2()}")
        return 0

    cohort = Path(args.cohort)
    stress = Path(args.stress_cohort) if args.stress_cohort else None
    if not _check(cohort) or (stress and not _check(stress)):
        return 2
    start, out = parse_week(args.week), Path(args.out)
    base = Path(args.runs_dir) / f"{out.stem}_{args.condition}"
    knowledge = None
    if args.mode == "p2":
        from knowledge.services import build_knowledge_services

        knowledge = build_knowledge_services()
        if not knowledge.available:
            print(f"warning: knowledge base unavailable: {knowledge.reason}", file=sys.stderr)
    print(f"{cohort} (condition {args.condition}, mode {args.mode})", file=sys.stderr)
    main_res = evaluate(cohort, args.condition, start, base / cohort.name, args.patients,
                        args.model, args.mode, knowledge)
    stress_res = None
    if stress:
        print(f"{stress} (condition {args.condition})", file=sys.stderr)
        stress_res = evaluate(stress, args.condition, start, base / stress.name, None,
                              args.model, args.mode, knowledge)
    main_sum = summarize(main_res)
    stress_sum = summarize(stress_res) if stress_res else None
    generated = datetime.now(UTC).strftime("%Y-%m-%d %H:%M UTC")
    notes_path = out.with_name(out.stem + ".notes.md")
    notes = notes_path.read_text().strip() if notes_path.exists() else ""
    md = render(main_res, main_sum, title=args.title, condition=args.condition,
                cohort=str(cohort), week=f"{start:%G-W%V}", generated=generated,
                stress=stress_res, stress_sum=stress_sum,
                stress_cohort=str(stress) if stress else "", notes=notes)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(md)
    meta = {"generated": generated, "week": f"{start:%G-W%V}", "condition": args.condition,
            "mode": args.mode,
            "cohort": str(cohort), "stress_cohort": str(stress) if stress else None}
    failures = [f.as_dict() for rr in (main_res + (stress_res or [])) for f in rr.failures]
    out.with_suffix(".json").write_text(json.dumps(
        {"meta": meta, "development": main_sum, "stress": stress_sum, "failures": failures},
        indent=2, default=str) + "\n")
    for name, s in (("development", main_sum), ("stress", stress_sum)):
        if s:
            a = s["anomalies"]
            print(f"{name}: anomaly P={a['precision']} R={a['recall']} F1={a['f1']}; decoy FP "
                  f"{s['decoy_false_positives']}; root-cause failures "
                  f"{s['root_cause_failures']}", file=sys.stderr)
    print(f"wrote {out} and {out.with_suffix('.json')}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
