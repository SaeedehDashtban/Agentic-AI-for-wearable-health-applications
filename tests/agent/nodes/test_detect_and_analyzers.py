"""Analyzers + rule-based detection against the generator's ground-truth labels (ADR 0008)."""

import json
from datetime import datetime

import pytest

from agent.graph import run_until
from agent.nodes import analyzers
from tests.agent.conftest import PATIENTS, new_state


def _dt(s):
    return datetime.fromisoformat(s.replace("Z", "+00:00"))


def _overlaps(a_start, a_end, b_start, b_end):
    return a_start < b_end and b_start < a_end


@pytest.fixture(scope="module")
def detected(cohort_dir):
    """state after detect_anomalies for all 10 patients (run once)."""
    from agent.audit import AuditLog
    from agent.graph import RunContext
    from agent.rules import load_rules
    from agent.tools import build_restricted_registry
    from agent.tools.technohealth import LocalTechnohealthClient

    client = LocalTechnohealthClient(cohort_dir)
    out = {}
    for pid in PATIENTS:
        ctx = RunContext(registry=build_restricted_registry(client), audit=AuditLog(),
                         rules=load_rules())
        out[pid] = run_until("detect_anomalies", new_state(pid), ctx)
    return out


def test_every_labelled_event_is_found_and_no_decoy_is_flagged(detected, cohort_dir):
    found, missed, decoy_fp = 0, [], []
    for pid, st in detected.items():
        flagged = [(a.type, a.start_utc, a.end_utc) for a in st.anomalies]
        flagged += [(i.type, i.start_utc, i.end_utc) for i in st.data_quality.issues]
        for lab in json.loads((cohort_dir / pid / "labels.json").read_text()):
            ls, le = _dt(lab["start_utc"]), _dt(lab["end_utc"])
            if lab["is_decoy"]:
                decoy_fp += [(pid, lab["label_id"]) for t, s, e in flagged
                             if t != "DATA_GAP" and _overlaps(s, e, ls, le)]
            elif any(t == lab["expected_flag"] and _overlaps(s, e, ls, le) for t, s, e in flagged):
                found += 1
            else:
                missed.append((pid, lab["label_id"], lab["expected_flag"]))
    assert missed == [] and decoy_fp == []
    assert found >= 9


def test_attention_levels_follow_max_severity(detected):
    assert detected["SYN-0009"].attention_level == "urgent-review"
    assert detected["SYN-0001"].attention_level == "routine"
    assert detected["SYN-0001"].anomalies == []


def test_anomalies_cite_their_rule_and_thresholds(detected):
    a = detected["SYN-0009"].anomalies[0]
    assert a.type == "HIGH_HR_AT_REST" and a.severity == "urgent-review"
    dumped = json.dumps(a.model_dump(mode="json"))
    assert a.rule_id == "R-HR-REST-01" and "rest_max_steps_per_min" in dumped  # threshold kept
    assert ".0 minutes" not in dumped and ".0 consecutive" not in dumped


def test_exercise_is_a_notable_event_not_an_anomaly(detected):
    notes = detected["SYN-0009"].notable_events
    assert any("exercise" in n.why_not_flagged for n in notes)


def test_all_analyzer_domains_are_filled(detected):
    st = detected["SYN-0009"]
    assert {"heart_rate", "activity", "sleep", "medication"} <= set(st.domain_results)


def test_analyzer_crash_becomes_insufficient_data(detected, monkeypatch, make_ctx):
    st = detected["SYN-0001"]

    def boom(state, ctx):
        raise ValueError("synthetic crash")

    monkeypatch.setattr(analyzers, "compute_activity", boom)
    out = analyzers.analyze_activity(st, make_ctx())
    assert out["domain_results"]["activity"].status == "insufficient_data"
    assert any("synthetic crash" in e for e in out["errors"])
