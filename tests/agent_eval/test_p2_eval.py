"""P2 evaluation metrics on fixed inputs: recall@k, MRR, checks, first-draft claim rate,
citation correctness, aggregation."""

import json

from agent_eval.compare import agg, citation_quality, first_draft
from agent_eval.retrieval_eval import QuestionResult, recall_at_k, reciprocal_rank, summarize


def test_recall_and_mrr():
    ranked = ["a", "b", "c", "d"]
    assert recall_at_k(ranked, ["c"], 1) == 0 and recall_at_k(ranked, ["c"], 3) == 1
    assert recall_at_k(ranked, ["x", "b"], 2) == 1                    # any expected item counts
    assert reciprocal_rank(ranked, ["c"]) == 1 / 3
    assert reciprocal_rank(ranked, ["z"]) == 0.0
    assert reciprocal_rank(["z"] * 10 + ["c"], ["c"]) == 0.0          # beyond the cutoff


def test_summary_checks_and_threshold_analysis():
    rs = [QuestionResult("S1", "shared", "dev", ["r1", "r2"], [0.8, 0.6], ["r1"]),
          QuestionResult("S2", "shared", "test", ["r3", "r4"], [0.7, 0.65], ["r4"]),
          QuestionResult("N1", "no_answer", "dev", ["r9"], [0.62]),
          QuestionResult("I1", "isolation", "test", ["hist:SYN-0010/x"], [0.6], passed=True)]
    s = summarize(rs)
    assert s["shared"]["recall@1"] == 0.5 and s["shared"]["mrr"] == 0.75
    assert s["checks"] == {"I1": True}
    t = s["scores"]["threshold_analysis"]
    assert t["candidate_min_score_from_dev"] == 0.62 and t["share_of_answerable_kept"] == 1.0
    assert [m["id"] for m in s["misses"]] == []


def _write(run_dir, reply, guard_issues, report=None, state=None):
    trace = run_dir / "trace"
    trace.mkdir(parents=True)
    (trace / "llm_calls.jsonl").write_text(json.dumps(
        {"prompt_id": "agent.write_narrative@v2", "reply": reply}) + "\n")
    (trace / "audit.jsonl").write_text(json.dumps(
        {"event": "guardrail", "narrative_source": "llm", "passed": not guard_issues,
         "issues": guard_issues}) + "\n")
    if report:
        (run_dir / "report.json").write_text(json.dumps(report))
        (trace / "state.json").write_text(json.dumps(state))


def test_first_draft_claim_rate(tmp_path):
    reply = json.dumps({"summary": "One. Two.", "findings": {"x": "Three."},
                        "questions": [{"question": "Why?"}],
                        "explanations": {"A1": "Four. [kb:a/b@1#1] Five. [kb:a/b@1#2]"},
                        "relations": {}})
    _write(tmp_path, f"Here you go: {reply}", [{"check": "uncited_claim"},
                                               {"check": "questions"}])   # 'questions' not a claim
    assert first_draft(tmp_path) == (1, 6)
    assert first_draft(tmp_path / "missing") is None


def test_citation_correctness(tmp_path):
    report = {"anomalies": [{"anomaly_id": "A1", "rule_id": "R-MED-01"}],
              "data_quality": [{"issue_id": "DQ1", "type": "DATA_GAP"}],
              "knowledge": {
                  "references": [{"ref_id": "kb:agent_rules/r-med-01@1#2"},
                                 {"ref_id": "kb:agent_rules/r-sleep-01@1#1"}],
                  "history": [{"ref_id": "hist:SYN-0004/2026-W09/a1"}],
                  "explanations": [
                      {"target": "A1", "citations": ["kb:agent_rules/r-med-01@1#2",
                                                     "kb:agent_rules/r-sleep-01@1#1",
                                                     "hist:SYN-0004/2026-W09/a1",
                                                     "kb:agent_rules/ghost@1#1"]}],
                  "relations": []}}
    state = {"knowledge": {"history": [{"ref_id": "hist:SYN-0004/2026-W09/a1",
                                        "text": "[2026-W09 · MISSED_MEDICATION · R-MED-01 · "
                                                "review · accepted]\nx"}]}}
    _write(tmp_path, "{}", [], report, state)
    q = citation_quality(tmp_path, {"r-med-01": {"R-MED-01"}, "r-sleep-01": {"R-SLEEP-01"}})
    assert (q["citations"], q["resolved"], q["relevant"]) == (4, 3, 2)


def test_aggregate_uses_anomaly_counts_only():
    rows = [{"tp": 2, "fp": 1, "fn": 0, "narrative_source": "llm", "final_issues": 0,
             "draft_issues": 2, "draft_sentences": 10, "citations": 4, "resolved": 4,
             "relevant": 3, "wall_s": 1.0, "tokens_in": 100},
            {"tp": 1, "fp": 0, "fn": 1, "narrative_source": "fallback", "final_issues": 0,
             "draft_issues": None, "draft_sentences": None, "wall_s": 3.0, "tokens_in": 300}]
    a = agg(rows)
    assert (a["precision"], a["recall"]) == (0.75, 0.75)
    assert a["draft_issues_per_100_sentences"] == 20.0 and a["fallback_runs"] == 1
    assert a["citation_relevant_pct"] == 75.0 and a["wall_s_mean"] == 2.0


def test_same_session_wall_s_uses_repeats_and_skips_fallbacks():
    from agent_eval.compare import same_session_wall_s

    rep = {"runs": {
        "P1 #1": {"development": {"SYN-0009": {"narrative_source": "llm", "wall_s": 74.0}}},
        "P2 #1": {"development": {"SYN-0009": {"narrative_source": "llm", "wall_s": 70.0}}},
        "P1 #2": {"development": {"SYN-0009": {"narrative_source": "llm", "wall_s": 61.0}}},
        "P2 #2": {"development": {"SYN-0009": {"narrative_source": "fallback", "wall_s": 5.0}}},
    }}
    assert same_session_wall_s(rep) == {"P1": [74.0, 61.0], "P2": [70.0]}
    del rep["runs"]["P2 #1"]                       # no LLM run left for P2
    assert same_session_wall_s(rep) is None
    assert same_session_wall_s(None) is None


def test_bar_panels_custom_labels():
    from agent_eval.charts import bar_panels

    svg = bar_panels("t", ["P1", "P2"], [("tokens", [9398.0, 12025.6], "tok", ["9.4k", "12.0k"]),
                                         ("calls", [8.3, 10.4], "")])
    assert ">9.4k<" in svg and ">12.0k<" in svg and "12025.6" not in svg
    assert ">8.3<" in svg and ">10.4<" in svg      # default label: value and unit
