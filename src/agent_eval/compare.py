"""P1 vs P2 end-to-end comparison and P2 ablations (eval/reports/prototype2.md).

    python -m agent_eval compare --part A         # LLM off: P1, P2, P2 k=3/5/10, P2 without history
    python -m agent_eval compare --part B         # Gemini pinned: P1, P2 on 5 dev patients
    python -m agent_eval compare --part repeats   # Gemini: 2 more runs x SYN-0009 x P1/P2
    python -m agent_eval compare --render         # write eval/reports/prototype2.md

Resumable: each finished run is saved immediately; a Gemini quota error stops the part, and
rerunning the same command after the quota resets continues where it stopped.

Each part writes ``eval/reports/prototype2_runs/<part>.json``; ``python -m agent_eval compare
--render`` turns the saved parts into the tables used by the report.

Metrics per configuration:
- anomaly precision / recall / F1 against the generator labels (same matching as prototype1);
- unsupported-claim rate: guardrail issues on the LLM's FIRST draft (numbers, uncited claims,
  invalid or unsupported citations, forbidden terms) per 100 sentences of that draft;
- citation correctness (P2): share of citations that resolve to a passage retrieved in this run
  AND are relevant (rule note tagged with the item's rule; history record with the same rule);
- latency (wall time per run, LLM time), tokens in/out per run (cost = tokens; $0 free tier).
"""

from __future__ import annotations

import json
import re
import statistics
import tomllib
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT_DIR = ROOT / "eval" / "reports" / "prototype2_runs"
RUNS_DIR = ROOT / "eval" / "runs" / "prototype2"
COHORTS = {"development": ROOT / "data/synthetic/default", "stress": ROOT / "data/synthetic/stress"}
DRAFT_CHECKS = {"numbers", "uncited_claim", "kb_numbers", "kb_citations", "forbidden_terms",
                "citations"}
DQ_RULE = {"DATA_GAP": "R-DQ-GAP-01", "LOW_COVERAGE": "R-DQ-GAP-01",
           "DATA_QUALITY_ISSUE": "R-DQ-ART-01"}
SENT = re.compile(r"(?<=[.!?])\s+(?!\[(?:kb|hist):)|(?<=\])\s+(?=[A-Z0-9\"'(])")


@dataclass(frozen=True)
class Config:
    label: str
    mode: str
    condition: str
    overrides: tuple = ()          # (("retrieval_k", 5),) ...


PARTS = {
    "A": [Config("P1", "p1", "A"), Config("P2", "p2", "A"),
          Config("P2 k=3", "p2", "A", (("retrieval_k", 3),)),
          Config("P2 k=5", "p2", "A", (("retrieval_k", 5),)),
          Config("P2 k=10", "p2", "A", (("retrieval_k", 10),)),
          Config("P2 no history", "p2", "A", (("use_history", False),))],
    "B": [Config("P1", "p1", "B"), Config("P2", "p2", "B")],
}
# Gemini scope, reduced for the free-tier quota (2026-12-15): the development patients where P2
# has something to add (findings to explain AND an earlier week to cite), run in both modes.
B_PATIENTS = ["SYN-0002", "SYN-0004", "SYN-0006", "SYN-0007", "SYN-0009"]
REPEAT_PATIENTS = ["SYN-0009"]
REPEATS = 2  # extra runs per mode; with the part-B run that gives 3 observations


# ---------------------------------------------------------------- per-run measurements

def _jsonl(path: Path) -> list[dict]:
    return [json.loads(x) for x in path.read_text().splitlines() if x.strip()] \
        if path.exists() else []


def manifest_rules() -> dict[str, set[str]]:
    rules: dict[str, set[str]] = {}
    for m in (ROOT / "data" / "kb_sources").glob("*/MANIFEST.toml"):
        for d in tomllib.loads(m.read_text()).get("documents", []):
            rules[d["doc_id"]] = set(d.get("rule_ids", []))
    return rules


def first_draft(run_dir: Path) -> tuple[int, int] | None:
    """(guardrail issues on the first LLM draft, sentences in that draft), or None (no LLM)."""
    calls = [c for c in _jsonl(run_dir / "trace" / "llm_calls.jsonl")
             if c.get("prompt_id", "").startswith("agent.write_narrative")]
    guards = [e for e in _jsonl(run_dir / "trace" / "audit.jsonl")
              if e.get("event") == "guardrail" and e.get("narrative_source") == "llm"]
    if not calls or not guards:
        return None
    try:
        draft = json.loads(re.search(r"\{.*\}", calls[0]["reply"], re.S).group(0))
    except (AttributeError, json.JSONDecodeError):
        return None
    texts = [draft.get("summary") or "", *(draft.get("findings") or {}).values(),
             *((q or {}).get("question", "") for q in draft.get("questions") or []),
             *(draft.get("explanations") or {}).values(), *(draft.get("relations") or {}).values()]
    sentences = sum(len([s for s in SENT.split(t) if s.strip()])
                    for t in texts if isinstance(t, str))
    issues = sum(1 for i in guards[0]["issues"] if i["check"] in DRAFT_CHECKS)
    return issues, sentences


def citation_quality(run_dir: Path, rules: dict[str, set[str]]) -> dict:
    """Citations in the saved P2 report: resolved (retrieved in this run) and relevant."""
    report = json.loads((run_dir / "report.json").read_text()) \
        if (run_dir / "report.json").exists() else {}
    k = report.get("knowledge")
    if not k:
        return {}
    state = json.loads((run_dir / "trace" / "state.json").read_text())
    hist_text = {h["ref_id"]: h["text"] for h in (state.get("knowledge") or {}).get("history", [])}
    retrieved = {r["ref_id"] for r in k["references"]} | {h["ref_id"] for h in k["history"]}
    item_rule = {a["anomaly_id"]: a["rule_id"] for a in report["anomalies"]}
    item_rule |= {i["issue_id"]: DQ_RULE.get(i["type"]) for i in report["data_quality"]}
    total = resolved = relevant = 0
    for e in k["explanations"]:
        rule = item_rule.get(e["target"])
        for c in e["citations"]:
            total += 1
            if c not in retrieved:
                continue
            resolved += 1
            if c.startswith("kb:"):
                doc = c.split("/", 1)[1].split("@", 1)[0]
                relevant += rule in rules.get(doc, set())
            else:
                relevant += f"· {rule} ·" in hist_text.get(c, "")
    for r in k["relations"]:
        rs = {item_rule.get(x) for x in r["ids"]}
        for c in r["citations"]:
            total += 1
            if c in retrieved:
                resolved += 1
                doc = c.split("/", 1)[1].split("@", 1)[0] if c.startswith("kb:") else ""
                relevant += bool(rs & rules.get(doc, set()))
    return {"citations": total, "resolved": resolved, "relevant": relevant,
            "references": len(k["references"]), "history": len(k["history"]),
            "explanations": len(k["explanations"]), "relations": len(k["relations"])}


ANOMALY_IDS = re.compile(r"^A\d+$")
DQ_FLAGS = {"DATA_GAP", "DATA_QUALITY_ISSUE", "LOW_COVERAGE"}


def quota_exhausted(run_dir: Path) -> bool:
    return any(e.get("event") == "llm_error" and "RESOURCE_EXHAUSTED" in e.get("error", "")
               for e in _jsonl(run_dir / "trace" / "audit.jsonl"))


def score_run_dir(run_dir: Path, cohort_dir: Path, pid: str, rules) -> dict | None:
    """Everything the comparison needs, computed from a finished run's files (so runs can be
    cached, resumed after a quota stop, and recovered). None if the run did not finish."""
    from agent.report.checks import run_checks
    from agent.state import AgentState
    from agent_eval.matching import load_labels, match, reported_items

    state_path = run_dir / "trace" / "state.json"
    if not state_path.exists():
        return None
    state = AgentState.from_checkpoint(state_path.read_text())
    report = json.loads((run_dir / "report.json").read_text()) \
        if (run_dir / "report.json").exists() else None
    m = match(load_labels(cohort_dir, pid), reported_items(report) if report else [])
    events = _jsonl(run_dir / "trace" / "audit.jsonl")
    llm = [e for e in events if e.get("event") == "llm_call"]
    fd = first_draft(run_dir)
    final = run_checks(report, state.attention_level, state.notable_events,
                       knowledge=state.knowledge) if report else []
    return {
        "patient_id": pid, "status": state.status.value,
        "wall_s": round(sum(e["duration_ms"] for e in events
                            if e.get("event") == "node_finished") / 1000, 3),
        "llm_calls": len(llm), "llm_latency_ms": round(sum(e.get("latency_ms") or 0
                                                           for e in llm), 1),
        "tokens_in": sum(e.get("prompt_tokens") or 0 for e in llm),
        "tokens_out": sum(e.get("output_tokens") or 0 for e in llm),
        "models": sorted({e["model"] for e in llm if e.get("model")}),
        "tool_calls": len(state.tool_calls), "narrative_source": state.narrative_source,
        "narrative_attempts": state.narrative_attempts,
        "quota_error": quota_exhausted(run_dir),
        "tp": sum(1 for _, r in m.matched if ANOMALY_IDS.match(r.item_id)),
        "fp": sum(1 for r in m.spurious if ANOMALY_IDS.match(r.item_id)),
        "fn": sum(1 for lb in m.missed if lb.flag and lb.flag not in DQ_FLAGS),
        "decoy_fp": len(m.decoy_hits),
        "draft_issues": fd[0] if fd else None, "draft_sentences": fd[1] if fd else None,
        "final_issues": len(final), **citation_quality(run_dir, rules)}


# ---------------------------------------------------------------- running a part (resumable)

def _key(cfg: Config, rep: int | None) -> str:
    return cfg.label if rep is None else f"{cfg.label} #{rep}"


def run_part(part: str, echo=print) -> Path:
    """Run (or resume) one part. Each finished run is saved at once; existing finished run
    folders are reused. With Gemini, a quota error ends the part cleanly: rerun the same command
    after the quota resets and it continues where it stopped."""
    from agent import config
    from agent.run import parse_week
    from agent.tools.technohealth import LocalTechnohealthClient
    from agent_eval.runner import run_patient
    from knowledge.services import build_knowledge_services

    knowledge = build_knowledge_services()
    if not knowledge.available:
        raise SystemExit(f"knowledge base unavailable: {knowledge.reason}")
    start = parse_week("2026-W10")
    all_patients = {c: sorted(p.name for p in d.iterdir() if p.is_dir()
                              and p.name.startswith("SYN")) for c, d in COHORTS.items()}
    if part == "A":
        jobs = [(cfg, None, all_patients) for cfg in PARTS["A"]]
    elif part == "B":
        jobs = [(cfg, None, {"development": B_PATIENTS}) for cfg in PARTS["B"]]
    else:
        jobs = [(cfg, r, {"development": REPEAT_PATIENTS}) for r in range(1, REPEATS + 1)
                for cfg in PARTS["B"]]
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    out = OUT_DIR / f"{part}.json"
    data = json.loads(out.read_text()) if out.exists() else {}
    data.setdefault("runs", {})
    data["meta"] = {"week": "2026-W10", "condition": "A" if part == "A" else "B",
                    "model": None if part == "A" else config.GEMINI_MODEL,
                    "temperature": config.LLM_TEMPERATURE, "model_fallback": False,
                    "corpus_versions": knowledge.corpus_versions}
    rules = manifest_rules()
    model = None if part == "A" else config.GEMINI_MODEL
    for cfg, rep, pats in jobs:
        key = _key(cfg, rep)
        tag = part if rep is None else f"repeat{rep}"
        for cohort, pids in pats.items():
            for pid in pids:
                bucket = data["runs"].setdefault(key, {}).setdefault(cohort, {})
                if pid in bucket:
                    continue
                cdir = COHORTS[cohort]
                run_dir = RUNS_DIR / tag / cfg.label.replace(" ", "_").replace("=", "") / \
                    cohort / pid
                row = score_run_dir(run_dir, cdir, pid, rules)
                if row is None or row["quota_error"]:
                    run_patient(pid, start, LocalTechnohealthClient(str(cdir)), cfg.condition,
                                cdir, run_dir.parent, model, cfg.mode,
                                knowledge if cfg.mode == "p2" else None, dict(cfg.overrides))
                    row = score_run_dir(run_dir, cdir, pid, rules)
                    how = "ran"
                else:
                    how = "reused"
                if row["quota_error"]:
                    out.write_text(json.dumps(data, indent=1) + "\n")
                    echo(f"  [{part}] {key} {pid}: Gemini quota exhausted; stopping. Rerun "
                         f"`python -m agent_eval compare --part {part}` after the quota resets.")
                    return out
                bucket[pid] = {**row, "mode": cfg.mode, "overrides": dict(cfg.overrides)}
                out.write_text(json.dumps(data, indent=1) + "\n")      # save after every run
                echo(f"  [{part}] {key:<16} {cohort:<11} {pid}: {how}, {row['narrative_source']}, "
                     f"{row['wall_s']:.1f}s, tokens {row['tokens_in']}/{row['tokens_out']}")
    return out


def progress(part: str) -> tuple[int, int]:
    data = json.loads((OUT_DIR / f"{part}.json").read_text()) \
        if (OUT_DIR / f"{part}.json").exists() else {"runs": {}}
    done = sum(len(p) for c in data["runs"].values() for p in c.values())
    if part == "B":   # count only the runs in scope
        done = sum(1 for c in data["runs"].values() for p in c.values() for pid in p
                   if pid in B_PATIENTS)
    total = {"A": 6 * 18, "B": 2 * len(B_PATIENTS),
             "repeats": 2 * REPEATS * len(REPEAT_PATIENTS)}[part]
    return done, total


# ---------------------------------------------------------------- aggregation for the report

def agg(rows: list[dict]) -> dict:
    """Aggregate run rows. Anomaly P/R/F1 from per-run anomaly-only counts."""
    tp, fp, fn = (sum(r[k] for r in rows) for k in ("tp", "fp", "fn"))

    def mean(key):
        vals = [r[key] for r in rows if r.get(key) is not None]
        return round(statistics.mean(vals), 3) if vals else None

    p = tp / (tp + fp) if tp + fp else 1.0
    rc = tp / (tp + fn) if tp + fn else 1.0
    d_iss = sum(r["draft_issues"] for r in rows if r.get("draft_issues") is not None)
    d_sen = sum(r["draft_sentences"] for r in rows if r.get("draft_sentences") is not None)
    cit = sum(r.get("citations", 0) for r in rows)
    return {"runs": len(rows), "precision": round(p, 3), "recall": round(rc, 3),
            "f1": round(2 * p * rc / (p + rc), 3) if p + rc else 0.0,
            "decoy_fp": sum(r.get("decoy_fp", 0) for r in rows),
            "draft_issues_per_100_sentences": round(100 * d_iss / d_sen, 2) if d_sen else None,
            "draft_runs_with_issues": sum(1 for r in rows if (r.get("draft_issues") or 0) > 0),
            "llm_drafts": sum(1 for r in rows if r.get("draft_sentences") is not None),
            "fallback_runs": sum(1 for r in rows if r["narrative_source"] == "fallback"),
            "final_issues": sum(r["final_issues"] for r in rows),
            "citations": cit,
            "citation_resolved_pct": round(100 * sum(r.get("resolved", 0) for r in rows) / cit, 1)
            if cit else None,
            "citation_relevant_pct": round(100 * sum(r.get("relevant", 0) for r in rows) / cit, 1)
            if cit else None,
            "references_per_run": mean("references"), "history_per_run": mean("history"),
            "wall_s_mean": mean("wall_s"), "llm_latency_ms_mean": mean("llm_latency_ms"),
            "tokens_in_mean": mean("tokens_in"), "tokens_out_mean": mean("tokens_out"),
            "tool_calls_mean": mean("tool_calls")}


# ---------------------------------------------------------------- report

def _load(name: str) -> dict | None:
    p = OUT_DIR / f"{name}.json"
    return json.loads(p.read_text()) if p.exists() else None


def _row(label, a, cols):
    def f(v):
        return "–" if v is None else (f"{v:g}" if isinstance(v, int | float) else str(v))
    return f"| {label} | " + " | ".join(f(a.get(c)) for c in cols) + " |"


def same_session_wall_s(rep: dict | None) -> dict[str, list[float]] | None:
    """Wall time of the repeat runs per mode (P1, P2). Unlike part B, the repeats of a patient
    run back to back in one session, so their run times are comparable. Fallback runs are
    skipped. None unless both modes have at least one LLM run."""
    out: dict[str, list[float]] = {"P1": [], "P2": []}
    for key, by_cohort in (rep or {}).get("runs", {}).items():
        mode = key.split()[0]
        for row in by_cohort.get("development", {}).values():
            if mode in out and row.get("narrative_source") == "llm" and row.get("wall_s"):
                out[mode].append(row["wall_s"])
    return out if out["P1"] and out["P2"] else None


def render(out_md: Path = ROOT / "eval" / "reports" / "prototype2.md") -> Path:
    from agent_eval.charts import bar_panels, line_chart

    fig_dir = out_md.parent / "figures"
    fig_dir.mkdir(parents=True, exist_ok=True)
    retr, A, B, rep = _load("retrieval"), _load("A"), _load("B"), _load("repeats")
    lines = ["# Prototype 2 evaluation", "",
             "*Generated by `python -m agent_eval compare --render` from "
             "`eval/reports/prototype2_runs/*.json`; the discussion is hand-written in "
             "[prototype2.notes.md](prototype2.notes.md) and appended below.*", ""]
    # -- retrieval
    if retr:
        s = retr["summary"]
        lines += ["## 1. Retrieval on the knowledge-base test set", "",
                  "[Test set](../kb/retrieval_set.json): 31 questions written before any run "
                  "(20 shared-collection, 6 history, 1 rejected-week check, 1 isolation check, "
                  "3 out-of-scope). Local `bge-small-en-v1.5`, vector search, no score "
                  "cut-off.", "",
                  "| Questions | n | recall@1 | recall@3 | recall@5 | recall@10 | MRR |",
                  "|---|---|---|---|---|---|---|"]
        cols = ["n", "recall@1", "recall@3", "recall@5", "recall@10", "mrr"]
        for key, label in (("shared_dev", "Shared, dev"), ("shared_test", "Shared, test"),
                           ("shared", "Shared, all"), ("history", "History, all"),
                           ("overall", "**All answerable**")):
            lines.append(_row(label, s[key], cols))
        ck = s["checks"]
        sc = s["scores"]
        h7, i1 = ("pass" if ck.get(x) else "FAIL" for x in ("H7", "I1"))
        lines += ["", f"- Rejected week never retrieved (H7): **{h7}**; isolation, only the "
                  f"run's patient returned (I1): **{i1}**.",
                  f"- Misses at k = 3: {', '.join(m['id'] for m in s['misses']) or 'none'}.",
                  f"- Scores: answerable questions' first relevant hit "
                  f"{sc['answerable_first_relevant']['min']:.3f}–"
                  f"{sc['answerable_first_relevant']['max']:.3f} (median "
                  f"{sc['answerable_first_relevant']['median']:.3f}); out-of-scope top hits "
                  + ", ".join(f"{k} {v:.3f}" for k, v in sc["no_answer_top"].items()) + ".", ""]
        ks = ["1", "3", "5", "10"]
        (fig_dir / "p2_recall_at_k.svg").write_text(line_chart(
            "Recall@k on the KB test set", [f"k={k}" for k in ks],
            {"Shared collections": [s["shared"][f"recall@{k}"] for k in ks],
             "Patient history": [s["history"][f"recall@{k}"] for k in ks]}, "recall"))
        lines += ["![Recall@k](figures/p2_recall_at_k.svg)", ""]
    # -- end to end
    cols = ["runs", "precision", "recall", "f1", "decoy_fp", "draft_issues_per_100_sentences",
            "fallback_runs", "final_issues", "citations", "citation_resolved_pct",
            "citation_relevant_pct", "references_per_run", "history_per_run", "wall_s_mean",
            "llm_latency_ms_mean", "tokens_in_mean", "tokens_out_mean", "tool_calls_mean"]
    head = ("| Config | Runs | P | R | F1 | Decoy FP | Draft issues /100 sent. | Fallback runs | "
            "Final issues | Citations | Resolved % | Relevant % | Refs/run | History/run | "
            "Wall s | LLM ms | Tokens in | Tokens out | Tool calls |")
    sep = "|" + "---|" * (len(cols) + 1)
    sections = ((B, "B", "2. End to end with Gemini (condition B, pinned model)"),
                (A, "A", "3. End to end without an LLM, and ablations (condition A)"))
    for part, name, title in sections:
        lines += [f"## {title}", ""]
        done, total = progress(name)
        if not part or not part.get("runs"):
            lines += [f"**Not run yet** ({done}/{total} runs).", ""]
            continue
        if done < total:
            lines += [f"**Incomplete: {done} of {total} runs** (Gemini free-tier quota). Tables "
                      "show only finished runs; compare P1 and P2 on the same patients only.", ""]
        if name == "B":
            m = part["meta"]
            lines += [f"Model `{m['model']}`, temperature {m['temperature']}, no model "
                      f"fallback; week 2026-W10; the {len(B_PATIENTS)} development patients with "
                      f"findings and an earlier week to cite ({', '.join(B_PATIENTS)}), each run "
                      "in both modes, so P1 and P2 are compared on the same patients.", ""]
        for cohort in ("development", "stress"):
            if not any(cohort in c for c in part["runs"].values()):
                continue
            lines += [f"**{cohort.capitalize()} cohort**", "", head, sep]
            for label, by_cohort in part["runs"].items():
                rows = [r for pid, r in by_cohort.get(cohort, {}).items()
                        if name != "B" or pid in B_PATIENTS]
                if rows:
                    lines.append(_row(label, agg(rows), cols))
            lines.append("")
    if B and len(B.get("runs", {})) == 2:
        p1, p2 = (agg([r for c in B["runs"][k].values() for pid, r in c.items()
                       if pid in B_PATIENTS]) for k in ("P1", "P2"))
        if p1["tokens_in_mean"] and p2["tokens_in_mean"]:
            lines += ["*Wall s and LLM ms above include free-tier rate-limit waits and retries, "
                      "and the runs span several days, so they are not comparable between P1 "
                      "and P2. The chart's time panel uses the same-session repeats (§4).*", ""]
            toks = [p1["tokens_in_mean"], p2["tokens_in_mean"]]
            panels = [(f"Prompt tokens per run, {len(B_PATIENTS)} patients (mean)", toks, "tok",
                       [f"{t / 1000:.1f}k tok" for t in toks])]
            same = same_session_wall_s(rep)
            if same:
                n = min(len(v) for v in same.values())
                walls = [round(sum(same[k]) / len(same[k]), 1) for k in ("P1", "P2")]
                panels.append((f"Wall time, {', '.join(REPEAT_PATIENTS)} repeats (mean of {n})",
                               walls, "s", [f"{w:.0f} s" for w in walls]))
            (fig_dir / "p2_cost_b.svg").write_text(bar_panels(
                "P1 vs P2 per run with Gemini", ["P1", "P2"], panels))
            lines += ["![P1 vs P2 cost](figures/p2_cost_b.svg)", ""]
    if A:
        lines += ["![P1 vs P2, LLM off](figures/p1_vs_p2_condition_a.svg)", ""]
        p1, p2 = (agg([r for c in A["runs"][k].values() for r in c.values()])
                  for k in ("P1", "P2"))
        (fig_dir / "p1_vs_p2_condition_a.svg").write_text(bar_panels(
            "P1 vs P2 per run, LLM off (18 patients)", ["P1", "P2"],
            [("Tool calls per run (mean)", [round(p1["tool_calls_mean"], 1),
                                            round(p2["tool_calls_mean"], 1)], ""),
             ("Wall time per run (mean)", [round(p1["wall_s_mean"], 2),
                                           round(p2["wall_s_mean"], 2)], "s")]))
    lines += ["## 4. Repeatability with Gemini (3 runs, SYN-0009)", ""]
    if rep and rep.get("runs") and B:
        for label in ("P1", "P2"):                     # the part-B run is observation #0
            r0 = B["runs"].get(label, {}).get("development", {}).get("SYN-0009")
            if r0:
                rep["runs"] = {f"{label} #0 (part B)": {"development": {"SYN-0009": r0}},
                               **rep["runs"]}
    if rep and rep.get("runs"):
        lines += ["Detection is rule-based, so flags are identical in every repeat; what can "
                  "vary is the LLM's text and cost.", "",
                  "| Run | Draft issues | Draft sentences | Tokens in | Tokens out | Narrative | "
                  "Wall s |", "|---|---|---|---|---|---|---|"]
        for key, by_cohort in rep["runs"].items():
            for pid, r in by_cohort.get("development", {}).items():
                lines.append(f"| {key} {pid} | {r['draft_issues']} | {r['draft_sentences']} | "
                             f"{r['tokens_in']} | {r['tokens_out']} | {r['narrative_source']} | "
                             f"{r['wall_s']} |")
        lines.append("")
    else:
        done, total = progress("repeats")
        lines += [f"**Not run yet** ({done}/{total} runs).", ""]
    notes = out_md.with_name("prototype2.notes.md")
    if notes.exists():
        lines += [notes.read_text().strip(), ""]
    out_md.write_text("\n".join(lines))
    return out_md
