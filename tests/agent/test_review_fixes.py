"""Regression tests for the v0.1 code review (docs/reviews/2026-12-13-src-critical-review.md)."""

import csv
import json
import shutil
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest

from agent import run as run_cli
from agent.graph import run_until, run_week, save_trace
from agent.llm import GeminiLLM
from agent.nodes._timeseries import runs
from agent.review import ReviewError, finalize
from agent.tools.technohealth import LocalTechnohealthClient
from tests.agent.conftest import new_state

T = datetime(2026, 3, 2, 10, 0, tzinfo=UTC)


def mins(*offsets):
    return [T + timedelta(minutes=m) for m in offsets]


# ---- C1: dip-tolerant runs -------------------------------------------------------------------

def test_runs_without_tolerance_split_on_any_gap():
    assert [n for _, _, n in runs(mins(0, 1, 2, 4, 5))] == [3, 2]


def test_runs_bridge_gaps_up_to_max():
    (r,) = runs(mins(0, 1, 2, 4, 5, 8), max_gap_minutes=2)  # gaps of 1 and 2 minutes
    assert r == (T, T + timedelta(minutes=9), 9)
    assert len(runs(mins(0, 1, 5, 6), max_gap_minutes=2)) == 2  # 3-minute gap breaks


def _cohort_with_dips(src, dst, pid="SYN-0001", dips=(10, 20)):
    """SYN-0001 with 140 bpm at rest Mon 10:00-10:40 and single-minute dips to 125."""
    shutil.copytree(src, dst, dirs_exist_ok=True)
    path = dst / pid / "observations.csv"
    rows = list(csv.DictReader(path.open()))
    for r in rows:
        ts = datetime.fromisoformat(r["timestamp_utc"].replace("Z", "+00:00"))
        if T <= ts < T + timedelta(minutes=40):
            minute = int((ts - T).total_seconds() // 60)
            if r["modality"] == "heart_rate":
                r["value"] = "125" if minute in dips else "140"
            elif r["modality"] == "steps":
                r["value"] = "0"
    with path.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=rows[0].keys())
        w.writeheader()
        w.writerows(rows)
    return dst


def test_episode_with_single_minute_dips_is_flagged(cohort_dir, tmp_path, make_ctx):
    data = _cohort_with_dips(cohort_dir, tmp_path)
    st = run_until("detect_anomalies", new_state("SYN-0001"),
                   make_ctx(client=LocalTechnohealthClient(data)))
    (a,) = [a for a in st.anomalies if a.type == "HIGH_HR_AT_REST"]
    assert (a.start_utc, a.end_utc) == (T, T + timedelta(minutes=40))
    stmt = a.evidence[0].statement
    assert "38 of 40 minutes at or above 130 bpm" in stmt and "at most 2 minutes" in stmt
    assert a.evidence[0].values["hr_mean_bpm"] == pytest.approx((38 * 140 + 2 * 125) / 40, 0.01)


def test_report_with_bridged_dips_passes_guardrail(cohort_dir, tmp_path, make_ctx):
    data = _cohort_with_dips(cohort_dir, tmp_path)
    st = run_week(new_state("SYN-0001"), make_ctx(client=LocalTechnohealthClient(data)))
    assert st.status.value == "awaiting_review" and st.guardrail.passed


def test_long_dip_still_splits(cohort_dir, tmp_path, make_ctx):
    data = _cohort_with_dips(cohort_dir, tmp_path, dips=(18, 19, 20))  # 3-minute dip
    st = run_until("detect_anomalies", new_state("SYN-0001"),
                   make_ctx(client=LocalTechnohealthClient(data)))
    assert not [a for a in st.anomalies if a.type == "HIGH_HR_AT_REST"]  # 18 + 19 min < 30


# ---- C2 / C5: review integrity ----------------------------------------------------------------

@pytest.fixture
def finished_run(make_ctx, tmp_path):
    run_dir = tmp_path / "run"
    ctx = make_ctx(run_dir=run_dir)
    st = run_week(new_state(), ctx)
    save_trace(st, ctx)
    return run_dir


def test_review_refuses_a_hand_edited_report(finished_run):
    path = finished_run / "report.json"
    report = json.loads(path.read_text())
    report["overview"]["summary"] = "Nothing to see here."
    path.write_text(json.dumps(report))
    with pytest.raises(ReviewError, match="differs from the guardrail-checked report"):
        finalize(finished_run, "accepted", "Dr Test")


def test_edits_require_accepted_with_edits(finished_run):
    with pytest.raises(ReviewError, match="accepted_with_edits"):
        finalize(finished_run, "accepted", "Dr Test", {"summary": "x"})


# ---- C3: a crashing node ends the run cleanly -------------------------------------------------

def _boom(state, ctx):
    raise KeyError("unexpected field")


def test_crashing_node_fails_cleanly_with_trace(monkeypatch, make_ctx):
    monkeypatch.setattr("agent.nodes.detect_anomalies.detect_anomalies", _boom)
    ctx = make_ctx()
    st = run_week(new_state(), ctx)
    assert st.status.value == "failed" and st.data_quality is not None  # last good state kept
    assert any("detect_anomalies: crashed (KeyError" in e for e in st.errors)
    crash = [e for e in ctx.audit.events if e["event"] == "node_crashed"]
    assert crash and "Traceback" in crash[0]["traceback"]


def test_run_cli_exit_3_on_crash(monkeypatch, cohort_dir, tmp_path):
    monkeypatch.setattr("agent.nodes.detect_anomalies.detect_anomalies", _boom)
    out = tmp_path / "r"
    assert run_cli.main(["--patient", "1", "--week", "2026-W10", "--out", str(out),
                         "--local", str(cohort_dir), "--llm", "off"]) == 3
    (run_dir,) = list(out.iterdir())
    summary = json.loads((run_dir / "run_summary.json").read_text())
    assert summary["status"] == "failed" and (run_dir / "trace" / "state.json").exists()


# ---- C4: Gemini notices go to stderr ----------------------------------------------------------

def test_gemini_notices_go_to_stderr(capsys):
    llm = GeminiLLM(client=SimpleNamespace(models=None))
    llm.log("retry notice")
    captured = capsys.readouterr()
    assert captured.out == "" and "retry notice" in captured.err
