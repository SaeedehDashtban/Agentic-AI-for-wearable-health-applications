"""patient_history: memory rules, code-generated records, and ACCESS CONTROL.

The isolation tests prove that a run for patient A can never retrieve patient B's records through
the retrieval layer, even when the query is B's own record text (the best possible match), when
the caller tries to supply a patient filter, or when a bug/tampering puts B's record in A's
collection (detected and refused).
"""

import itertools
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from agent.memory import MemoryRuleError, MemoryStore, week_from_report
from knowledge.embedding import HashEmbedder
from knowledge.history import (
    AccessDenied,
    HistoryRetriever,
    HistoryScope,
    IsolationViolation,
    backfill,
    build_records,
    collection_for,
    index_week,
    make_history_sink,
    sync_patient,
)
from knowledge.retrieval import search
from knowledge.store.base import Record
from knowledge.store.chroma import ChromaStore

PATIENTS = [f"SYN-{i:04d}" for i in range(1, 11)]
# give every patient a DIFFERENT finding so B's text would be a strong match for B's records only
FINDINGS = ["HIGH_HR_AT_REST", "LOW_HR_EPISODE", "MISSED_MEDICATION", "POOR_SLEEP_STREAK",
            "STRESS_EPISODE", "ELEVATED_RESTING_HR", "LOW_ACTIVITY_DAY", "HIGH_HR_AT_REST",
            "MISSED_MEDICATION", "LOW_HR_EPISODE"]


def report(pid: str, week_start: str, decision="accepted", finding="HIGH_HR_AT_REST",
           summary="NARRATIVE-MARKER summary text", comments="COMMENT-MARKER"):
    start = datetime.fromisoformat(week_start.replace("Z", "+00:00"))
    return {
        "report_id": f"WR-{pid}-{start:%Y-%m-%d}",
        "patient": {"patient_id": pid}, "period": {"start_utc": week_start},
        "overview": {"attention_level": "review", "summary": summary,
                     "key_metrics": [{"name": "resting_hr_mean", "value": 60 + int(pid[-2:]),
                                      "unit": "bpm", "scope": "7 of 7 days"}]},
        "anomalies": [{"anomaly_id": "A1", "type": finding, "severity": "review",
                       "rule_id": f"R-{finding[:6]}",
                       "description": f"{finding} detected for {pid}",
                       "start_utc": week_start, "end_utc": week_start, "confidence": "high",
                       "evidence": [{"statement": f"Evidence for {pid}: value {int(pid[-2:])}."}],
                       "data_quality_caveat": None}],
        "data_quality": [{"issue_id": "DQ1", "type": "DATA_GAP", "device": "fitbit",
                          "modalities": ["heart_rate"], "start_utc": week_start,
                          "end_utc": week_start, "coverage_pct": 55.0,
                          "impact": f"No heart rate data for {pid} that night."}],
        "provenance": {"run_id": f"run-{pid}-{start:%G-W%V}"},
        "review": {"required": True, "reviewed_by": "dr.test", "reviewed_at_utc": week_start,
                   "decision": decision, "comments": comments},
    }


WEEKS = ["2026-02-02T00:00:00Z", "2026-02-09T00:00:00Z", "2026-02-16T00:00:00Z",
         "2026-02-23T00:00:00Z"]


@pytest.fixture
def memory(tmp_path):
    return MemoryStore(tmp_path / "memory.db")


@pytest.fixture
def populated(tmp_path, memory):
    """10 patients x 4 accepted weeks in memory and in their patient_history collections."""
    store, emb = ChromaStore("persistent", path=tmp_path / "chroma"), HashEmbedder()
    for pid, finding in zip(PATIENTS, FINDINGS, strict=True):
        for ws in WEEKS:
            memory.record_week(week_from_report(report(pid, ws, finding=finding), "simulated"))
        sync_patient(store, emb, memory, pid)
    return store, emb, HistoryRetriever(store, emb, audit_log=tmp_path / "audit.jsonl")


# ---------------------------------------------------------------- memory rules

def test_only_accepted_weeks_are_stored(memory):
    with pytest.raises(MemoryRuleError, match="only accepted"):
        week_from_report(report("SYN-0001", WEEKS[0], decision="rejected"), "clinician")
    with pytest.raises(MemoryRuleError):
        week_from_report(report("SYN-0001", WEEKS[0], decision=None), "clinician")
    w = week_from_report(report("SYN-0001", WEEKS[0], decision="accepted_with_edits"), "clinician")
    memory.record_week(w)
    assert [x.week for x in memory.weeks("SYN-0001")] == ["2026-W06"]


def test_weeks_are_per_patient_newest_first_and_before_week(memory):
    for pid in ("SYN-0001", "SYN-0002"):
        for ws in WEEKS:
            memory.record_week(week_from_report(report(pid, ws), "simulated"))
    got = memory.weeks("SYN-0001", before_week="2026-W09", n=2)
    assert [w.week for w in got] == ["2026-W08", "2026-W07"]
    assert {w.patient_id for w in memory.weeks("SYN-0001")} == {"SYN-0001"}
    with pytest.raises(MemoryRuleError):
        memory.weeks("' OR 1=1 --")                                   # ids are validated


def test_retention_drops_old_weeks(tmp_path):
    m = MemoryStore(tmp_path / "m.db", retention_weeks=2)
    for ws in WEEKS:
        removed = m.record_week(week_from_report(report("SYN-0003", ws), "clinician"))
    assert removed == ["2026-W07"] and [w.week for w in m.weeks("SYN-0003")] == ["2026-W09",
                                                                                 "2026-W08"]


def test_records_are_code_generated_without_narrative_or_comments():
    w = week_from_report(report("SYN-0004", WEEKS[1], finding="MISSED_MEDICATION"), "simulated")
    recs = build_records(w)
    assert [r[0] for r in recs] == ["hist:SYN-0004/2026-W07/summary", "hist:SYN-0004/2026-W07/a1",
                                    "hist:SYN-0004/2026-W07/dq1"]
    blob = json.dumps(recs)
    assert "NARRATIVE-MARKER" not in blob and "COMMENT-MARKER" not in blob
    assert "(simulated review)" in recs[0][1] and "MISSED_MEDICATION" in recs[1][1]
    for _, _, md in recs:
        assert md["patient_id"] == "SYN-0004" and md["week"] == "2026-W07"
        assert md["sensitivity"] == "confidential" and md["review_source"] == "simulated"


def test_index_is_idempotent_and_follows_memory(tmp_path, memory):
    store, emb = ChromaStore("persistent", path=tmp_path / "c"), HashEmbedder()
    for ws in WEEKS:
        memory.record_week(week_from_report(report("SYN-0005", ws), "clinician"))
    sync_patient(store, emb, memory, "SYN-0005")
    n = store.count(collection_for("SYN-0005"))
    assert n == 12                                                     # 4 weeks x 3 records
    assert sync_patient(store, emb, memory, "SYN-0005")["records_written"] == 0
    index_week(store, emb, memory.weeks("SYN-0005")[0])
    assert store.count(collection_for("SYN-0005")) == n                # re-index: no duplicates
    memory.retention_weeks = 1
    memory.apply_retention("SYN-0005")
    r = sync_patient(store, emb, memory, "SYN-0005")
    assert sorted(r["weeks_removed"]) == ["2026-W06", "2026-W07", "2026-W08"]
    assert store.count(collection_for("SYN-0005")) == 3


# ---------------------------------------------------------------- ACCESS CONTROL

def test_patient_a_never_retrieves_patient_b(populated):
    """For every ordered pair (A, B), A != B: query A's history with each of B's record texts.
    Only A's records may come back. 90 pairs x 12 queries."""
    store, emb, retriever = populated
    b_texts = {}
    for pid in PATIENTS:
        col = store._col(collection_for(pid))
        b_texts[pid] = col.get(where={"kind": "chunk"}, include=["documents"])["documents"]
    for a, b in itertools.permutations(PATIENTS, 2):
        for text in b_texts[b]:
            hits = retriever.search(HistoryScope(a, "run-test"), text, k=10)
            assert hits, (a, b)
            assert all(h.metadata["patient_id"] == a and h.id.startswith(f"hist:{a}/")
                       for h in hits), (a, b, [h.id for h in hits])
            assert not any(b in h.text for h in hits), (a, b)


def test_caller_cannot_supply_or_override_the_patient_filter(populated):
    _, _, retriever = populated
    scope = HistoryScope("SYN-0001", "run-test")
    for where in ({"patient_id": "SYN-0002"},
                  {"$or": [{"patient_id": "SYN-0002"}, {"week": "2026-W06"}]},
                  {"$and": [{"record_type": "anomaly"}, {"patient_id": {"$ne": "SYN-0001"}}]}):
        with pytest.raises(AccessDenied):
            retriever.search(scope, "high heart rate", where=where)


def test_scope_is_required_and_patient_ids_are_validated(populated):
    _, _, retriever = populated
    with pytest.raises(AccessDenied):
        retriever.search("SYN-0001", "anything")                       # a bare id is not a scope
    for bad in ("", "*", "SYN-0001/../SYN-0002", "SYN-0001 OR 1=1", "a"):
        with pytest.raises(Exception):  # noqa: B017 - any refusal is fine; nothing may be read
            retriever.search(HistoryScope(bad, "run-test"), "anything")


def test_shared_search_path_refuses_history_collections(populated):
    store, emb, _ = populated
    with pytest.raises(AccessDenied, match="HistoryRetriever"):
        search(store, emb, collection_for("SYN-0002"), "high heart rate")


def test_tampered_collection_is_detected_and_audited(populated, tmp_path):
    """Simulate a bug: B's record written into A's collection. The retriever must refuse."""
    store, emb, retriever = populated
    vec = emb.embed_passages(["planted record"])[0]
    store.upsert(collection_for("SYN-0001"), [Record(
        "hist:SYN-0002/2026-W06/a1", "planted record", vec,
        {"patient_id": "SYN-0002", "week": "2026-W06", "doc_id": "2026-W06", "version": 1,
         "doc_sha256": "x", "file_sha256": "x", "record_type": "anomaly",
         "week_start_int": 20260202})])
    # the mandatory filter alone already excludes it ...
    hits = retriever.search(HistoryScope("SYN-0001", "run-test"), "planted record", k=20)
    assert all(h.metadata["patient_id"] == "SYN-0001" for h in hits)
    # ... and a record that claims to be A's but carries B's id is caught by the post-check
    store.upsert(collection_for("SYN-0001"), [Record(
        "hist:SYN-0002/2026-W07/a1", "planted twice", vec,
        {"patient_id": "SYN-0001", "week": "2026-W07", "doc_id": "2026-W07", "version": 1,
         "doc_sha256": "x", "file_sha256": "x", "record_type": "anomaly",
         "week_start_int": 20260209})])
    with pytest.raises(IsolationViolation):
        retriever.search(HistoryScope("SYN-0001", "run-test"), "planted twice", k=20)
    events = [json.loads(x) for x in (tmp_path / "audit.jsonl").read_text().splitlines()]
    assert events[-1]["event"] == "history_isolation_violation"
    assert events[-1]["foreign_ids"] == ["hist:SYN-0002/2026-W07/a1"]


def test_before_week_and_record_type_filters(populated):
    _, _, retriever = populated
    hits = retriever.search(HistoryScope("SYN-0001", "r", before_week="2026-W08"), "summary", k=20)
    assert hits and {h.metadata["week"] for h in hits} <= {"2026-W06", "2026-W07"}
    hits = retriever.search(HistoryScope("SYN-0001", "r"), "x", k=20, record_types=["anomaly"])
    assert hits and {h.metadata["record_type"] for h in hits} == {"anomaly"}


def test_retrievals_are_audited_without_text(populated, tmp_path):
    _, _, retriever = populated
    retriever.search(HistoryScope("SYN-0003", "run-x"), "secret query words", k=2)
    last = json.loads((tmp_path / "audit.jsonl").read_text().splitlines()[-1])
    assert last["event"] == "history_retrieval" and last["patient_id"] == "SYN-0003"
    assert len(last["record_ids"]) == 2 and "secret" not in json.dumps(last)


# ---------------------------------------------------------------- finalize hook + backfill

@pytest.fixture
def sink(tmp_path):
    return make_history_sink(store=ChromaStore("persistent", path=tmp_path / "hc"),
                             embedder=HashEmbedder(),
                             memory=MemoryStore(tmp_path / "hm.db"))


def test_backfill_end_to_end(history_cohort_dir, tmp_path, sink):
    """Real agent runs (LLM off) on prior weeks of the generated cohort, simulated review,
    one deliberate rejection; then retrieval through the access-controlled layer."""
    results = backfill(Path(history_cohort_dir), 4, tmp_path / "runs", sink,
                       reject={("SYN-0009", "2026-W07")}, patients=["SYN-0009", "SYN-0001"],
                       echo=lambda *_: None)
    assert [r["status"] for r in results].count("rejected") == 1
    assert all(r["status"] in ("accepted", "rejected") for r in results)
    weeks = {w.week: w for w in sink.memory.weeks("SYN-0009")}
    assert set(weeks) == {"2026-W06", "2026-W08", "2026-W09"}           # W07 rejected: absent
    assert all(w.review_source == "simulated" and w.reviewed_by == "simulated-review"
               for w in weeks.values())
    assert [a["type"] for a in weeks["2026-W08"].anomalies] == ["HIGH_HR_AT_REST"]  # injected
    retriever = HistoryRetriever(sink.state["store"], HashEmbedder())
    hits = retriever.search(HistoryScope("SYN-0009", "run-w10", before_week="2026-W10"),
                            "high heart rate at rest", k=3)
    assert hits[0].id == "hist:SYN-0009/2026-W08/a1"
    assert not any("2026-W07" in h.id for h in retriever.search(
        HistoryScope("SYN-0009", "r"), "missed medication doses", k=20))
    assert all(h.metadata["patient_id"] == "SYN-0001" for h in retriever.search(
        HistoryScope("SYN-0001", "r"), "high heart rate at rest", k=20))


def test_finalize_hook_stores_accepted_and_skips_rejected(finished_run_factory, sink):
    from agent.review import finalize

    accepted, rejected = finished_run_factory("SYN-0009"), finished_run_factory("SYN-0002")
    finalize(accepted, "accepted", "Dr Test", history_sink=sink)
    finalize(rejected, "rejected", "Dr Test", history_sink=sink)
    assert [w.week for w in sink.memory.weeks("SYN-0009")] == ["2026-W10"]
    assert sink.memory.weeks("SYN-0002") == []
    audit = (accepted / "trace" / "audit.jsonl").read_text()
    assert '"history_recorded"' in audit


def test_finalize_never_blocked_by_a_failing_sink(finished_run_factory):
    from agent.review import finalize

    def broken(report, source):
        raise RuntimeError("disk full")

    run = finished_run_factory("SYN-0009")
    report, warnings = finalize(run, "accepted", "Dr Test", history_sink=broken)
    assert report["status"] == "reviewed"
    assert any("history not stored" in w and "disk full" in w for w in warnings)


@pytest.fixture
def finished_run_factory(local_client, tmp_path):
    """Runs awaiting review for the current week (2026-W10), built like tests/agent's."""
    from agent.audit import AuditLog
    from agent.graph import RunContext, run_week, save_trace
    from agent.rules import load_rules
    from agent.state import AgentState, RunConfig
    from agent.tools import build_restricted_registry

    start = datetime(2026, 3, 2, tzinfo=UTC)

    def _make(pid):
        run_dir = tmp_path / f"run-{pid}"
        audit = AuditLog(run_dir / "trace" / "audit.jsonl", run_id=f"run-{pid}")
        ctx = RunContext(registry=build_restricted_registry(local_client, audit=audit),
                         audit=audit, rules=load_rules(), llm=None, run_dir=run_dir)
        state = AgentState(config=RunConfig(run_id=f"run-{pid}", patient_id=pid,
                                            window_start=start,
                                            window_end=start + timedelta(days=7),
                                            llm_enabled=False))
        state = run_week(state, ctx)
        save_trace(state, ctx)
        return run_dir

    return _make


def test_r6_reject_flag_replaces_the_default(monkeypatch, tmp_path):
    """--reject X means exactly X; --no-default-reject means none (review R6)."""
    import knowledge.history as h

    captured = []
    monkeypatch.setattr(h, "backfill", lambda *a, **k: captured.append(a[4]) or [])
    common = ["--embedder", "hash", "--store", "ephemeral", "--runs-dir", str(tmp_path)]
    monkeypatch.setattr(h, "make_history_sink",
                        lambda *a, **k: type("S", (), {"memory": None})())
    for argv, expected in (([], {("SYN-0009", "2026-W07")}),
                           (["--reject", "SYN-0001:2026-W06"], {("SYN-0001", "2026-W06")}),
                           (["--no-default-reject"], set())):
        h.main(["backfill", *common, *argv])
        assert captured[-1] == expected, argv
