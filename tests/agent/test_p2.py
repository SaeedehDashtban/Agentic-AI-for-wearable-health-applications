"""Prototype 2 (ADR 0021): restricted retrieval tools, relate_findings / retrieve_context, cited
background, guardrail on uncited claims, and --mode p1|p2. All offline (hash embedder, temp KB)."""

import json
import re
import shutil
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from p1_fingerprint import DATA as P1_DATA
from p1_fingerprint import fingerprints

from agent.audit import AuditLog
from agent.graph import RunContext, run_week
from agent.llm import MockLLM
from agent.memory import MemoryStore, week_from_report
from agent.report.checks import run_checks
from agent.report.knowledge import CITE_RE, sentences
from agent.report.render import render_markdown
from agent.rules import load_rules
from agent.state import (
    AgentState,
    Anomaly,
    DataQualityIssue,
    DataQualityReport,
    Evidence,
    RunConfig,
)
from agent.tools import build_restricted_registry
from agent.tools.base import WeekCache
from agent.tools.models import ToolError, ToolErrorCode
from knowledge.config import REPO_ROOT, ChunkingConfig, CollectionConfig, KnowledgeConfig
from knowledge.embedding import HashEmbedder
from knowledge.history import sync_patient
from knowledge.ingest.chunker import Chunker
from knowledge.ingest.pipeline import ingest_collection
from knowledge.services import build_knowledge_services, unavailable
from knowledge.store.chroma import ChromaStore
from sandbox.simulated_llm import simulated_agent_llm

S, E = datetime(2026, 3, 2, tzinfo=UTC), datetime(2026, 3, 9, tzinfo=UTC)
PATIENTS = [f"SYN-{i:04d}" for i in range(1, 11)]


def hist_report(pid, week_start, finding="HIGH_HR_AT_REST", rule="R-HR-REST-01"):
    return {"report_id": f"WR-{pid}-{week_start[:10]}", "patient": {"patient_id": pid},
            "period": {"start_utc": week_start},
            "overview": {"attention_level": "urgent-review", "summary": "x",
                         "key_metrics": [{"name": "resting_hr_mean", "value": 64.0,
                                          "unit": "bpm", "scope": "7 of 7 days"}]},
            "anomalies": [{"anomaly_id": "A1", "type": finding, "severity": "urgent-review",
                           "rule_id": rule,
                           "description": "Heart rate at or above 130 bpm for 45 minutes "
                                          "while at rest.",
                           "start_utc": week_start, "end_utc": week_start, "confidence": "high",
                           "evidence": [{"statement": "45 samples, mean 141.2 bpm."}],
                           "data_quality_caveat": None}],
            "data_quality": [], "provenance": {"run_id": f"run-{pid}"},
            "review": {"reviewed_by": "simulated-review", "reviewed_at_utc": week_start,
                       "decision": "accepted", "comments": None}}


@pytest.fixture(scope="module")
def kb(tmp_path_factory):
    """Seed corpus ingested with the hash embedder + history for SYN-0009 and SYN-0002."""
    tmp = tmp_path_factory.mktemp("kb")
    cfg = KnowledgeConfig(
        sources_dir=tmp / "src", audit_log=tmp / "audit.jsonl", embedder="hash",
        embedding_model="hash", embedding_batch_size=16, model_cache_dir=tmp / "m",
        embedding_cache=tmp / "cache.sqlite", store="persistent", store_path=tmp / "chroma",
        store_host="127.0.0.1", store_port=8001,
        chunking=ChunkingConfig(version="heading-v1", max_tokens=350, min_split_tokens=250,
                                overlap_tokens=50),
        collections={n: CollectionConfig(scope="shared", allowed_classifications=c) for n, c in
                     {"clinical_guidelines": ["public"],
                      "agent_rules": ["public", "internal"],
                      "platform_docs": ["public", "internal"]}.items()})
    shutil.copytree(REPO_ROOT / "data" / "kb_sources", cfg.sources_dir)
    for lock in cfg.sources_dir.glob("*/LOCK.json"):
        lock.unlink()
    store, emb = ChromaStore("persistent", path=cfg.store_path), HashEmbedder()
    for name in cfg.collections:
        ingest_collection(cfg, name, store, emb, Chunker(cfg.chunking))
    memory = MemoryStore(tmp / "memory.db")
    for pid in ("SYN-0009", "SYN-0002"):
        memory.record_week(week_from_report(hist_report(pid, "2026-02-16T00:00:00Z"), "simulated"))
    memory.record_week(week_from_report(hist_report("SYN-0009", "2026-03-02T00:00:00Z"),
                                        "clinician"))      # the CURRENT week: must not be returned
    for pid in ("SYN-0009", "SYN-0002"):
        sync_patient(store, emb, memory, pid)
    services = build_knowledge_services(cfg, store=store, embedder=emb)
    assert services.available, services.reason
    return services


def run(local_client, pid, *, mode="p2", knowledge=None, llm=None, run_dir=None):
    audit = AuditLog(run_dir / "trace" / "audit.jsonl" if run_dir else None, run_id="t")
    reg = build_restricted_registry(local_client, audit=audit)
    reg.knowledge = knowledge
    ctx = RunContext(registry=reg, audit=audit, rules=load_rules(), llm=llm, run_dir=run_dir,
                     mode=mode)
    st = run_week(AgentState(config=RunConfig(run_id="t", patient_id=pid, window_start=S,
                                              window_end=E, llm_enabled=llm is not None)), ctx)
    return st, ctx


# ---------------------------------------------------------------- P1 unchanged

def test_p1_reports_unchanged(local_client):
    """--mode p1 reproduces the reports recorded before any P2 change (20 fingerprints)."""
    assert fingerprints(local_client, mode="p1") == json.loads(P1_DATA.read_text())


def test_p1_is_the_default_and_never_retrieves(local_client, kb):
    st, ctx = run(local_client, "SYN-0009", mode="p1", knowledge=kb)
    assert ctx.mode == "p1" and "knowledge" not in st.report
    assert st.report["schema_version"] == "1.0"
    assert not any(t.tool in ("search_guidelines", "get_patient_history") for t in st.tool_calls)
    assert RunContext(registry=None, audit=AuditLog()).mode == "p1"     # agent.toml default


# ---------------------------------------------------------------- restricted tools

def test_tool_schemas_and_allowlists(local_client):
    reg = build_restricted_registry(local_client)
    assert reg.granted("retrieve_context") == ["get_patient_history", "search_guidelines"]
    assert reg.granted("relate_findings") == ["get_patient_history", "search_guidelines"]
    assert reg.granted("investigate") == ["get_signal_window"]          # the LLM gets no retrieval
    hist = next(t for t in reg.llm_specs("retrieve_context") if t["name"] == "get_patient_history")
    assert "patient_id" not in hist["input_schema"]["properties"]
    assert hist["input_schema"].get("additionalProperties") is False


def _week(pid):
    return WeekCache(patient_id=pid, start_utc=S, end_utc=E)


def test_tool_refusals(local_client, kb):
    reg = build_restricted_registry(local_client)
    reg.knowledge, reg.week = kb, _week("SYN-0009")
    cases = [("investigate", "search_guidelines", {"query": "heart rate"},
              ToolErrorCode.NOT_PERMITTED),
             ("retrieve_context", "get_patient_history",
              {"query": "heart rate", "patient_id": "SYN-0002"}, ToolErrorCode.INVALID_ARGS),
             ("retrieve_context", "search_guidelines",
              {"query": "x", "collections": ["patient_history__SYN-0002"]},
              ToolErrorCode.INVALID_ARGS),
             ("retrieve_context", "search_guidelines", {"query": "heart", "rule_id": "DROP"},
              ToolErrorCode.INVALID_ARGS)]
    for node, tool, args, code in cases:
        with pytest.raises(ToolError) as exc:
            reg.call(node, tool, args)
        assert exc.value.code == code, (tool, args)
    reg.knowledge = unavailable("index stale")
    with pytest.raises(ToolError) as exc:
        reg.call("retrieve_context", "search_guidelines", {"query": "heart rate"})
    assert exc.value.code == ToolErrorCode.UNAVAILABLE


def test_history_tool_is_scoped_by_the_loaded_week(local_client, kb):
    reg = build_restricted_registry(local_client)
    reg.knowledge = kb
    for pid, other in (("SYN-0009", "SYN-0002"), ("SYN-0002", "SYN-0009")):
        reg.week = _week(pid)
        items = reg.call("retrieve_context", "get_patient_history",
                         {"query": "high heart rate at rest", "k": 5}).output.items
        assert items and all(i.ref_id.startswith(f"hist:{pid}/") for i in items)
        assert not any(other in i.ref_id or other in i.text for i in items)
        assert {i.week for i in items} == {"2026-W08"}                   # never the current week
    reg.week = _week("SYN-0001")                                         # no history at all
    assert reg.call("retrieve_context", "get_patient_history",
                    {"query": "high heart rate"}).output.items == []


# ---------------------------------------------------------------- P2 graph

@pytest.mark.parametrize("pid", PATIENTS)
def test_p2_detection_identical_to_p1_and_every_explanation_cited(local_client, kb, pid):
    p1, _ = run(local_client, pid, mode="p1")
    p2, _ = run(local_client, pid, knowledge=kb)
    assert p2.status.value == "awaiting_review" and p2.guardrail.passed
    strip = ("schema_version", "knowledge", "provenance", "generated_at_utc")
    assert ({k: v for k, v in p1.report.items() if k not in strip}
            == {k: v for k, v in p2.report.items() if k not in strip})    # flags, numbers, text
    k = p2.report["knowledge"]
    assert p2.report["schema_version"] == "2.0" and k["status"] == "ok"
    retrieved = {r["ref_id"] for r in k["references"]} | {h["ref_id"] for h in k["history"]}
    for e in k["explanations"]:
        for s in sentences(e["text"]):
            assert CITE_RE.search(s), (pid, s)
        assert set(e["citations"]) <= retrieved
    targets = {a["anomaly_id"] for a in p2.report["anomalies"]}
    assert targets <= {e["target"] for e in k["explanations"]}           # every anomaly explained


def test_p2_history_recall_and_rendering(local_client, kb):
    st, _ = run(local_client, "SYN-0009", knowledge=kb)
    k = st.report["knowledge"]
    assert [h["ref_id"] for h in k["history"]] == ["hist:SYN-0009/2026-W08/a1"]
    md = render_markdown(st.report)
    assert "[Patient history, 2026-W08]" in md and "(simulated review)" in md
    assert "[Missed medication (rule R-MED-01), Why it can fire without a missed dose]" in md
    assert "[kb:" not in md and "[hist:" not in md                       # ids rendered for readers


def test_p2_with_simulated_llm_passes_guardrail(local_client, kb):
    st, ctx = run(local_client, "SYN-0009", knowledge=kb, llm=MockLLM(simulated_agent_llm))
    assert st.narrative_source == "llm" and st.guardrail.passed
    assert any(t["prompt_id"] == "agent.write_narrative@v2" for t in ctx.llm_trace)
    st1, ctx1 = run(local_client, "SYN-0009", mode="p1", llm=MockLLM(simulated_agent_llm))
    assert {t["prompt_id"] for t in ctx1.llm_trace} >= {"agent.write_narrative@v1"}
    assert not any(t["prompt_id"].endswith("@v2") for t in ctx1.llm_trace)   # P1 stays on v1


# ---------------------------------------------------------------- guardrail on claims

@pytest.fixture
def p2_state(local_client, kb):
    st, _ = run(local_client, "SYN-0009", knowledge=kb)
    return st


def _issues(st, mutate):
    report = json.loads(json.dumps(st.report))
    mutate(report)
    return [(i.check, i.message) for i in run_checks(report, st.attention_level,
                                                     st.notable_events, knowledge=st.knowledge)]


def test_guardrail_accepts_the_cited_report(p2_state):
    assert _issues(p2_state, lambda r: None) == []


@pytest.mark.parametrize("mutate, check, words", [
    (lambda r: r["knowledge"]["explanations"][0].update(
        text="Heart rate above the threshold is a warning sign."), "uncited_claim",
     "must cite"),
    (lambda r: r["knowledge"]["explanations"][0].update(
        text="The rule needs 90 minutes. [kb:agent_rules/r-hr-rest-01@1#1]"), "kb_numbers", "90"),
    (lambda r: r["knowledge"]["explanations"][0].update(
        text="Something. [kb:clinical_guidelines/made-up@1#1]"), "kb_citations",
     "not retrieved"),
    (lambda r: r["knowledge"]["explanations"][0].update(
        text="Seen before. [hist:SYN-0002/2026-W08/a1]"), "kb_citations", "not retrieved"),
    (lambda r: r["overview"].update(
        summary=r["overview"]["summary"] + " According to the guidelines this is common."),
     "uncited_claim", "according to"),
    (lambda r: r["overview"].update(
        summary=r["overview"]["summary"] + " The absence of an intake record may mean a "
                                           "logging gap rather than a missed dose."),
     "uncited_claim", "repeats retrieved guideline text"),
    (lambda r: r["questions_for_clinician"][0].update(
        question="Is this heart rate typically seen in this patient?"), "uncited_claim",
     "typically"),
])
def test_guardrail_rejects_uncited_or_unsupported_claims(p2_state, mutate, check, words):
    issues = _issues(p2_state, mutate)
    assert any(c == check and words.lower() in m.lower() for c, m in issues), issues


def test_cited_guideline_sentence_in_summary_is_allowed(p2_state):
    def add(r):
        r["overview"]["summary"] += (" The absence of an intake record may mean a logging gap "
                                     "rather than a missed dose. [kb:agent_rules/r-med-01@1#2]")
    assert _issues(p2_state, add) == []


def test_uncited_llm_claims_are_retried_then_replaced(local_client, kb):
    """End to end: an LLM that keeps writing an uncited explanation never reaches the clinician."""
    def bad_reply(prompt):
        if "TASK: write_narrative" in prompt:
            reply = json.loads(simulated_agent_llm(prompt))
        elif "TASK: revise_narrative" in prompt:
            reply = json.loads(re.search(r"<draft_json>\n(.*?)\n</draft_json>", prompt,
                                         re.S).group(1))
        else:
            return simulated_agent_llm(prompt)          # investigate behaves normally
        reply["explanations"]["A1"] = "This pattern is dangerous and needs attention."
        return json.dumps(reply)

    st, ctx = run(local_client, "SYN-0009", knowledge=kb, llm=MockLLM(bad_reply))
    assert st.narrative_source == "fallback" and st.guardrail.passed
    assert st.narrative_attempts == 3
    revise = [t for t in ctx.llm_trace if t["prompt_id"] == "agent.revise_narrative@v2"]
    assert revise and "[uncited_claim]" in revise[0]["prompt"]           # feedback came from code
    a1 = next(e for e in st.report["knowledge"]["explanations"] if e["target"] == "A1")
    assert "dangerous" not in a1["text"] and a1["citations"]


# ---------------------------------------------------------------- relations and degradation

def _dq(issue_id, start, end):
    return DataQualityIssue(issue_id=issue_id, type="DATA_GAP", device="fitbit",
                            modalities=["heart_rate", "steps"], start_utc=start, end_utc=end,
                            coverage_pct=50.0, impact="No data.", evidence_refs=["tc-01"])


def _anomaly(aid, typ, start, end, rule):
    return Anomaly(anomaly_id=aid, type=typ, severity="review", start_utc=start, end_utc=end,
                   description="d", rule_id=rule, confidence="high",
                   evidence=[Evidence(tool_call_id="tc-01", statement="s")])


def test_relate_findings_pairs_co_occurring_findings(local_client):
    from agent.nodes.p2_nodes import relate_findings

    t = datetime(2026, 3, 3, 10, tzinfo=UTC)
    state = AgentState(
        config=RunConfig(run_id="t", patient_id="SYN-0009", window_start=S, window_end=E),
        data_quality=DataQualityReport(coverage={}, usable_domains=set(), unusable_reasons={},
                                       issues=[_dq("DQ1", t, t + timedelta(hours=3))]),
        anomalies=[_anomaly("A1", "HIGH_HR_AT_REST", t + timedelta(hours=1),
                            t + timedelta(hours=2), "R-HR-REST-01"),
                   _anomaly("A2", "MISSED_MEDICATION", t + timedelta(hours=8),
                            t + timedelta(hours=9), "R-MED-01"),
                   _anomaly("A3", "LOW_HR_EPISODE", t + timedelta(days=2),
                            t + timedelta(days=2, hours=1), "R-HR-LOW-01")])
    reg = build_restricted_registry(local_client)
    out = relate_findings(state, RunContext(registry=reg, audit=AuditLog()))
    got = {(tuple(r.ids), r.kind) for r in out["relations"]}
    assert got == {(("A1", "A2"), "same_day"), (("A1", "DQ1"), "overlap"),
                   (("A2", "DQ1"), "same_day")}                          # A1/A3: same domain
    assert out["knowledge"].status == "unavailable"                      # no KB configured


def test_p2_without_knowledge_base_still_reports(local_client, tmp_path):
    st, _ = run(local_client, "SYN-0009", knowledge=unavailable("index stale: run ingest"),
                run_dir=tmp_path / "run")
    assert st.status.value == "awaiting_review" and st.guardrail.passed
    k = st.report["knowledge"]
    assert k["status"] == "unavailable" and k["explanations"] == []
    md = (tmp_path / "run" / "report.md").read_text()
    assert "References unavailable. The reference library was not available" in md
    assert "index stale" not in md and "run ingest" not in md      # R8: no internals for readers
    audit = (tmp_path / "run" / "trace" / "audit.jsonl").read_text()
    assert "index stale: run ingest" in audit                       # ... but kept for operators


def test_run_cli_mode_p2_degrades_without_index(tmp_path, cohort_dir, capsys, monkeypatch):
    from agent.run import main

    monkeypatch.setenv("KNOWLEDGE_EMBEDDER", "hash")                     # no model download
    monkeypatch.setenv("KNOWLEDGE_SOURCES_DIR", str(tmp_path / "empty_sources"))
    shutil.copytree(REPO_ROOT / "data" / "kb_sources", tmp_path / "empty_sources")
    monkeypatch.setenv("KNOWLEDGE_STORE", "ephemeral")
    for lock in (tmp_path / "empty_sources").glob("*/LOCK.json"):
        lock.unlink()                                                    # => stale / never ingested
    code = main(["--patient", "9", "--week", "2026-W10", "--llm", "off", "--mode", "p2",
                 "--local", str(cohort_dir), "--out", str(tmp_path / "out")])
    out = capsys.readouterr()
    assert code == 0 and '"mode": "p2"' in out.out
    assert "knowledge base unavailable" in out.err
    report = json.loads(next(Path(tmp_path / "out").glob("*/report.json")).read_text())
    assert report["knowledge"]["status"] == "unavailable"


# ---------------------------------------------------------------- review fixes (2026-12-14)

def test_r7_explanation_numbers_must_come_from_the_cited_source(p2_state):
    """45 is a number of THIS week's report (facts), but not in the rule note: an explanation
    must not attribute it to the cited guideline."""
    week_number = next(n for n in ("40", "45", "139.8", "143") if n in json.dumps(p2_state.report))
    issues = _issues(p2_state, lambda r: r["knowledge"]["explanations"][0].update(
        text=f"The rule needs {week_number} minutes. [kb:agent_rules/r-hr-rest-01@1#1]"))
    assert any(c == "kb_numbers" and week_number in m for c, m in issues), issues


def test_r9_expiry_is_judged_on_the_report_week(local_client, kb, monkeypatch):
    seen = []
    original = type(kb).search

    def spy(self, *a, **kw):
        seen.append(kw.get("on"))
        return original(self, *a, **kw)

    monkeypatch.setattr(type(kb), "search", spy)
    reg = build_restricted_registry(local_client)
    reg.knowledge, reg.week = kb, _week("SYN-0009")
    reg.call("retrieve_context", "search_guidelines", {"query": "heart rate"})
    assert seen and set(seen) == {E.date()}                           # not date.today()


def test_uncited_sentence_after_a_cited_one_is_caught(p2_state):
    """Regression (found 2026-12-14): 'Fact. [kb:x] Claim.' used to count as one cited sentence."""
    issues = _issues(p2_state, lambda r: r["knowledge"]["explanations"][0].update(
        text=r["knowledge"]["explanations"][0]["text"] + " This pattern is dangerous."))
    assert any(c == "uncited_claim" and "every sentence" in m for c, m in issues), issues
