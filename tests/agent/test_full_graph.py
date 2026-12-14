"""Full graph: routing, reflection loop, bounded tool use, human-review checkpoint, graceful
failure (design §2.9, ADR 0009). Offline: local cohort + ScriptedLLM / MockLLM."""

import copy
import json
import shutil
from datetime import timedelta

import pytest

from agent.graph import run_until, run_week, save_trace
from agent.llm import LLMError, MockLLM, ScriptedLLM
from agent.report.narrative import fallback_narrative
from agent.review import ReviewError, finalize
from agent.tools.technohealth import LocalTechnohealthClient, TechnohealthError
from sandbox.simulated_llm import simulated_agent_llm
from tests.agent.conftest import S, new_state


@pytest.fixture(scope="module")
def good_narrative(cohort_dir):
    """A narrative the guardrail accepts (the template one, as JSON) and a bad copy (141 bpm)."""
    from agent.audit import AuditLog
    from agent.graph import RunContext
    from agent.rules import load_rules
    from agent.tools import build_restricted_registry

    ctx = RunContext(registry=build_restricted_registry(LocalTechnohealthClient(cohort_dir)),
                     audit=AuditLog(), rules=load_rules())
    report = run_until("assemble_report", new_state("SYN-0009"), ctx).report
    good = fallback_narrative(report, ctx.max_questions)
    bad = copy.deepcopy(good)
    bad["summary"] = bad["summary"].replace("139.8 bpm", "141 bpm")
    return json.dumps(good), json.dumps(bad)


def routes(ctx):
    return [e["decision"] for e in ctx.audit.events if e["event"] == "route"]


# ---- reflection loop (M2: external feedback from the guardrail) ------------------------------

def test_good_narrative_first_try(make_ctx, good_narrative):
    llm = ScriptedLLM([good_narrative[0]])
    st = run_week(new_state(llm=True), make_ctx(llm=llm, investigate=False))
    assert st.status.value == "awaiting_review"
    assert (st.narrative_source, st.narrative_attempts) == ("llm", 1)
    assert st.report["provenance"]["llm_models"] == ["scripted"]


def test_bad_then_good_uses_guardrail_feedback(make_ctx, good_narrative):
    good, bad = good_narrative
    llm = ScriptedLLM([bad, good])
    ctx = make_ctx(llm=llm, investigate=False)
    st = run_week(new_state(llm=True), ctx)
    assert (st.narrative_source, st.narrative_attempts, st.guardrail.passed) == ("llm", 2, True)
    assert "141" in llm.calls[1].prompt  # the revise prompt carries the guardrail issue
    assert "retry_write_narrative" in routes(ctx)


def test_three_bad_narratives_fall_back_to_template(make_ctx, good_narrative):
    bad = good_narrative[1]
    ctx = make_ctx(llm=ScriptedLLM([bad, bad, bad]), investigate=False)
    st = run_week(new_state(llm=True), ctx)
    assert st.status.value == "awaiting_review"
    assert (st.narrative_source, st.narrative_attempts) == ("fallback", 3)
    assert "141" not in st.report["overview"]["summary"]
    assert routes(ctx)[-2:] == ["fallback_narrative", "human_review"]


def test_invalid_json_is_retried(make_ctx, good_narrative):
    st = run_week(new_state(llm=True), make_ctx(
        llm=ScriptedLLM(["Sure! Here is the report.", good_narrative[0]]), investigate=False))
    assert (st.narrative_source, st.narrative_attempts) == ("llm", 2)


def test_llm_outage_falls_back_and_run_succeeds(make_ctx):
    ctx = make_ctx(llm=ScriptedLLM([LLMError("503 overloaded")]))
    st = run_week(new_state(llm=True), ctx)
    assert st.status.value == "awaiting_review" and st.narrative_source == "fallback"
    assert ctx.llm_down and len(ctx.llm.calls) == 1  # circuit breaker: no more calls
    assert any("LLM unavailable" in e for e in st.errors)
    assert any(e["event"] == "llm_error" for e in ctx.audit.events)


def test_no_llm_uses_template_without_investigate(make_ctx):
    ctx = make_ctx(llm=None)
    st = run_week(new_state(), ctx)
    assert st.status.value == "awaiting_review" and st.narrative_source == "fallback"
    assert "skip_investigate" in routes(ctx) and st.llm_models_used == []


# ---- investigate (M3: bounded tool use) -------------------------------------------------------

def _tool(modality="steps", start="2026-03-02T10:00:00Z", end="2026-03-02T10:40:00Z", tool=None):
    return json.dumps({"tool": tool or "get_signal_window",
                       "args": {"modality": modality, "start_utc": start, "end_utc": end}})


def test_investigate_calls_tool_and_keeps_only_grounded_output(make_ctx, good_narrative):
    final = {"final": {
        "observations": [
            {"text": "Steps were near zero during A1.", "cites": ["A1"], "tool_call_ids": []},
            {"text": "Invented.", "cites": ["A9"]},  # cites nothing that exists -> dropped
        ],
        "questions": [
            {"question": "Was the patient resting during A1?", "related_ids": ["A1"]},
            {"question": "Tell me more", "related_ids": ["A1"]},  # not a question -> dropped
        ]}}
    ctx = make_ctx(llm=ScriptedLLM([_tool(), json.dumps(final), good_narrative[0]]))
    st = run_week(new_state(llm=True), ctx)
    inv = [r for r in st.tool_calls if r.node == "investigate"]
    assert len(inv) == 1 and inv[0].status == "ok" and inv[0].requested_by == "llm"
    assert [o.cites for o in st.observations] == [["A1"]]
    assert [q.question for q in st.candidate_questions] == ["Was the patient resting during A1?"]
    assert st.status.value == "awaiting_review"


def test_investigate_denied_tool_and_bad_args_do_not_crash(make_ctx, good_narrative):
    replies = [_tool(tool="get_patient_profile"),               # not allowlisted for investigate
               _tool(start="2026-03-20T10:00:00Z", end="2026-03-20T11:00:00Z"),  # out of week
               json.dumps({"final": {"observations": [], "questions": []}}), good_narrative[0]]
    st = run_week(new_state(llm=True), make_ctx(llm=ScriptedLLM(replies)))
    inv = [r for r in st.tool_calls if r.node == "investigate"]
    assert inv and all(r.status != "ok" for r in inv)
    assert st.status.value == "awaiting_review"


def test_investigate_budget_is_enforced(make_ctx, good_narrative):
    replies = [_tool(start=f"2026-03-0{d}T10:00:00Z", end=f"2026-03-0{d}T11:00:00Z")
               for d in range(2, 8)] + [good_narrative[0]]
    st = run_week(new_state(llm=True), make_ctx(llm=ScriptedLLM(replies)))
    ok = [r for r in st.tool_calls if r.node == "investigate" and r.status == "ok"]
    assert len(ok) <= st.config.max_tool_calls
    assert st.status.value == "awaiting_review"


def test_simulated_llm_runs_whole_graph(make_ctx):
    st = run_week(new_state(llm=True), make_ctx(llm=MockLLM(simulated_agent_llm)))
    assert st.status.value == "awaiting_review" and st.narrative_source == "llm"
    assert st.guardrail.passed


# ---- routing / graceful failure ---------------------------------------------------------------

@pytest.mark.parametrize("state", [
    new_state("P001"),                                           # not a synthetic id
    new_state(end=S + timedelta(days=6)),                        # not 7 days
    new_state(start=S + timedelta(hours=3), end=S + timedelta(days=7, hours=3)),  # not 00:00
])
def test_scope_gate_rejects_and_nothing_is_loaded(make_ctx, state):
    ctx = make_ctx()
    st = run_week(state, ctx)
    assert st.status.value == "failed" and st.errors
    assert not ctx.registry.records


class DownClient:
    def __getattr__(self, name):
        def fail(*a, **k):
            raise TechnohealthError("connection refused", status_code=None, retryable=True)
        return fail


def test_api_down_fails_cleanly(make_ctx):
    ctx = make_ctx(client=DownClient())
    st = run_week(new_state(), ctx)
    assert st.status.value == "failed" and st.report is None
    assert any("UNAVAILABLE" in e for e in st.errors)


def test_insufficient_data_still_produces_a_report(make_ctx, cohort_dir, tmp_path):
    shutil.copytree(cohort_dir, tmp_path, dirs_exist_ok=True)
    for f in ("observations.csv", "sleep_sessions.csv"):
        p = tmp_path / "SYN-0001" / f
        p.write_text(p.read_text().splitlines()[0] + "\n")  # header only
    ctx = make_ctx(client=LocalTechnohealthClient(tmp_path))
    st = run_week(new_state("SYN-0001"), ctx)
    assert "insufficient_data" in routes(ctx)
    assert st.status.value == "awaiting_review" and st.anomalies == []
    assert st.report["data_quality"]


# ---- human_review checkpoint + review CLI -----------------------------------------------------

@pytest.fixture
def finished_run(make_ctx, tmp_path):
    run_dir = tmp_path / "run"
    ctx = make_ctx(run_dir=run_dir)
    st = run_week(new_state(), ctx)
    save_trace(st, ctx)
    return run_dir, st


def test_human_review_writes_files_and_stops(finished_run):
    run_dir, st = finished_run
    assert st.status.value == "awaiting_review"
    for f in ("report.json", "report.md", "trace/state.json", "trace/audit.jsonl",
              "trace/llm_calls.jsonl"):
        assert (run_dir / f).exists(), f
    report = json.loads((run_dir / "report.json").read_text())
    assert report["status"] == "draft_pending_review" and report["review"]["reviewed_by"] is None
    assert "pending clinician review" in (run_dir / "report.md").read_text()
    audit = (run_dir / "trace" / "audit.jsonl").read_text()
    assert '"timestamp_utc"' not in audit  # no raw patient rows in the audit log


def test_review_accept(finished_run):
    run_dir, _ = finished_run
    report, warnings = finalize(run_dir, "accepted", "Dr Test")
    assert report["status"] == "reviewed" and report["review"]["reviewed_by"] == "Dr Test"
    assert warnings == []
    assert "Reviewed by Dr Test" in (run_dir / "report.md").read_text()
    with pytest.raises(ReviewError, match="not awaiting_review"):
        finalize(run_dir, "accepted", "Dr Test")  # a run is reviewed once


def test_review_edits_are_checked_but_not_blocked(finished_run):
    run_dir, _ = finished_run
    edits = {"summary": "Possible tachycardia on Mon 2 Mar; otherwise unremarkable."}
    report, warnings = finalize(run_dir, "accepted_with_edits", "Dr Test", edits)
    assert report["overview"]["summary"] == edits["summary"]
    assert any("forbidden_terms" in w for w in warnings)
    assert "review_recorded" in (run_dir / "trace" / "audit.jsonl").read_text()


def test_review_requires_reviewer_and_edits(finished_run):
    run_dir, _ = finished_run
    with pytest.raises((ValueError, ReviewError)):
        finalize(run_dir, "accepted", "  ")
    with pytest.raises(ReviewError, match="needs --edits"):
        finalize(run_dir, "accepted_with_edits", "Dr Test")


def test_review_reject(finished_run):
    run_dir, _ = finished_run
    report, _ = finalize(run_dir, "rejected", "Dr Test", comments="wrong patient week")
    assert report["status"] == "rejected"
