"""End-to-end harness on generated cohorts (condition A, offline) + error attribution."""

import json
from pathlib import Path

import pytest

from agent.rules import load_rules
from agent.run import parse_week
from agent.tools.technohealth import LocalTechnohealthClient
from agent_eval.__main__ import main
from agent_eval.errors import BY_DESIGN, WEAKNESS, below_threshold
from agent_eval.matching import load_labels
from agent_eval.report import summarize
from agent_eval.runner import run_patient
from sandbox.generator import generate_cohort

ROOT = Path(__file__).resolve().parents[2]
WEEK = parse_week("2026-W10")


@pytest.fixture(scope="module")
def stress_dir(tmp_path_factory):
    out = tmp_path_factory.mktemp("stress")
    generate_cohort(ROOT / "sandbox" / "cohorts" / "stress.json", out)
    return out


@pytest.fixture(scope="module")
def dev_results(cohort_dir, tmp_path_factory):
    client = LocalTechnohealthClient(str(cohort_dir))
    runs = tmp_path_factory.mktemp("runs")
    return [run_patient(pid, WEEK, client, "A", cohort_dir, runs)
            for pid in client.list_patients()]


def test_dev_cohort_baseline(dev_results):
    s = summarize(dev_results)
    assert s["completed"] == s["runs"] == 10
    assert s["labels"] == {"positive_anomaly": 9, "positive_dq": 5, "decoys": 7}
    assert s["anomalies"]["recall"] == 1.0 and s["anomalies"]["precision"] == 1.0
    assert s["decoy_false_positives"] == 0
    assert s["guardrail"]["violations_in_saved_reports"] == 0
    assert s["citations"][0] == s["citations"][1] > 0
    assert s["replay"][0] == s["replay"][1] > 0
    assert s["llm"]["calls_per_run"] == 0 and s["root_cause_failures"] == 0


def test_run_writes_trace(dev_results):
    r = next(x for x in dev_results if x.patient_id == "SYN-0009")
    assert (Path(r.run_dir) / "report.md").exists()
    assert (Path(r.run_dir) / "trace" / "audit.jsonl").exists()
    assert r.node_ms["detect_anomalies"] >= 0


def test_below_threshold_classification(stress_dir):
    rules = load_rules()
    by_id = {lab.label_id: lab for pid in ("SYN-0101", "SYN-0107", "SYN-0104")
             for lab in load_labels(stress_dir, pid)}
    assert "min_run_minutes" in below_threshold(by_id["SYN-0101-E1"], rules)
    assert "min_missed_dose_streak" in below_threshold(by_id["SYN-0104-E1"], rules)
    assert below_threshold(by_id["SYN-0107-E1"], rules) is None  # 131 bpm, 35 min: above


def test_stress_failures_are_attributed(stress_dir, tmp_path):
    client = LocalTechnohealthClient(str(stress_dir))
    res = {pid: run_patient(pid, WEEK, client, "A", stress_dir, tmp_path)
           for pid in ("SYN-0101", "SYN-0103", "SYN-0107")}
    f101 = [f for f in res["SYN-0101"].failures if f.category == "missed_anomaly"]
    assert [(f.node, f.cause) for f in f101] == [("analyze_cardio", BY_DESIGN)]
    f103 = [f for f in res["SYN-0103"].failures if f.category == "missed_anomaly"]
    assert [(f.node, f.cause) for f in f103] == [("detect_anomalies", BY_DESIGN)]
    # Known weakness (prototype1.md, example B): a 35-min episode around 131 bpm contains a
    # 3-minute dip below 130, longer than max_dip_minutes = 2, so it still splits. Update when the
    # dip tolerance is decided (question for the professor).
    f107 = [f for f in res["SYN-0107"].failures if f.category == "missed_anomaly"]
    assert [(f.node, f.cause) for f in f107] == [("analyze_cardio", WEAKNESS)]
    att = [f for f in res["SYN-0107"].failures if f.category == "attention_mismatch"]
    assert att and att[0].cause == "downstream of SYN-0107-E1"
    tally = summarize(list(res.values()))["error_tally"]
    assert "attention_mismatch" not in json.dumps(tally)  # downstream not recounted


def test_cli_writes_markdown_and_json(cohort_dir, stress_dir, tmp_path):
    out = tmp_path / "p1.md"
    assert main(["run", "--cohort", str(cohort_dir), "--stress-cohort", str(stress_dir),
                 "--out", str(out), "--runs-dir", str(tmp_path / "runs")]) == 0
    md = out.read_text()
    for heading in ("## 1. Baseline results", "## 2. Stress cohort", "Error analysis",
                    "## Example A: a good report", "## Example B: failure analysis"):
        assert heading in md
    data = json.loads(out.with_suffix(".json").read_text())
    assert data["development"]["anomalies"]["f1"] == 1.0
    assert data["stress"]["root_cause_failures"] >= 1
    assert data["meta"]["condition"] == "A"


def test_cli_missing_cohort(tmp_path):
    assert main(["run", "--cohort", str(tmp_path / "nope"), "--stress-cohort", "",
                 "--out", str(tmp_path / "x.md")]) == 2
