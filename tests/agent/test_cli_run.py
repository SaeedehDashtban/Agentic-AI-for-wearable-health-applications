"""python -m agent.run / python -m agent.review, and the TOML config file."""

import json
from datetime import UTC, datetime
from pathlib import Path

import pytest

from agent import review as review_cli
from agent import run as run_cli
from agent.config import load_config
from agent.rules import load_rules


@pytest.mark.parametrize("raw,expected", [("P001", "SYN-0001"), ("1", "SYN-0001"),
                                          ("syn-0009", "SYN-0009"), ("P10", "SYN-0010"),
                                          ("bob", "bob")])
def test_normalize_patient(raw, expected):
    assert run_cli.normalize_patient(raw) == expected


def test_parse_week():
    assert run_cli.parse_week("2026-W10") == datetime(2026, 3, 2, tzinfo=UTC)
    assert run_cli.parse_week("2026-03-02") == datetime(2026, 3, 2, tzinfo=UTC)
    with pytest.raises(ValueError):
        run_cli.parse_week("week ten")


def _only_run(out: Path) -> Path:
    (run_dir,) = [p for p in out.iterdir() if p.is_dir()]
    return run_dir


@pytest.mark.parametrize("llm,source", [("mock", "llm"), ("off", "fallback")])
def test_run_cli_writes_report_and_trace(cohort_dir, tmp_path, capsys, llm, source):
    out = tmp_path / "reports"
    code = run_cli.main(["--patient", "P009", "--week", "2026-W10", "--out", str(out),
                         "--local", str(cohort_dir), "--llm", llm])
    assert code == 0
    run_dir = _only_run(out)
    for f in ("report.json", "report.md", "run_summary.json", "trace/state.json",
              "trace/audit.jsonl", "trace/llm_calls.jsonl"):
        assert (run_dir / f).exists(), f
    summary = json.loads(capsys.readouterr().out)
    assert summary["status"] == "awaiting_review" and summary["narrative_source"] == source
    assert summary["attention_level"] == "urgent-review"
    events = [json.loads(line)["event"] for line in
              (run_dir / "trace" / "audit.jsonl").read_text().splitlines()]
    assert events[0] == "run_started" and "route" in events and "node_finished" in events
    if llm == "mock":
        calls = (run_dir / "trace" / "llm_calls.jsonl").read_text().splitlines()
        assert calls and {"node", "prompt", "reply"} <= set(json.loads(calls[0]))

    # then the review CLI finalizes it
    assert review_cli.main(["--run-dir", str(run_dir), "--decision", "accepted",
                            "--reviewer", "Dr Test"]) == 0
    assert json.loads((run_dir / "report.json").read_text())["status"] == "reviewed"
    assert review_cli.main(["--run-dir", str(run_dir), "--decision", "accepted",
                            "--reviewer", "Dr Test"]) == 2  # already reviewed


def test_run_cli_out_of_scope_patient_fails_with_exit_2(cohort_dir, tmp_path):
    out = tmp_path / "reports"
    assert run_cli.main(["--patient", "bob", "--week", "2026-W10", "--out", str(out),
                         "--local", str(cohort_dir), "--llm", "off"]) == 2
    run_dir = _only_run(out)
    summary = json.loads((run_dir / "run_summary.json").read_text())
    assert summary["status"] == "failed" and not (run_dir / "report.json").exists()
    assert (run_dir / "trace" / "state.json").exists()


def test_run_cli_gemini_without_key_degrades_to_template(cohort_dir, tmp_path, monkeypatch,
                                                         capsys):
    # empty (not deleted): load_dotenv never overrides an existing variable, so the real key in
    # .env cannot leak into this test, and no network call is made.
    monkeypatch.setenv("GEMINI_API_KEY", "")
    monkeypatch.setattr("dotenv.load_dotenv", lambda *a, **k: False)
    code = run_cli.main(["--patient", "1", "--week", "2026-W10", "--out", str(tmp_path),
                         "--local", str(cohort_dir), "--llm", "gemini"])
    captured = capsys.readouterr()
    assert code == 0
    summary = json.loads(captured.out)
    assert summary["narrative_source"] == "fallback" and summary["warnings"]


def test_bad_week_exit_2(tmp_path):
    assert run_cli.main(["--patient", "1", "--week", "soon", "--out", str(tmp_path)]) == 2


# ---- config file ------------------------------------------------------------------------------

def test_default_config_has_llm_agent_and_rules_sections():
    cfg = load_config()
    assert cfg["llm"]["model"] and 0 <= cfg["llm"]["temperature"] <= 1
    assert cfg["agent"]["max_narrative_attempts"] == 3
    assert load_rules().detection.elevated_rhr_delta_bpm == cfg["rules"]["detection"][
        "elevated_rhr_delta_bpm"]


def test_custom_config_changes_thresholds(tmp_path):
    text = load_config()["_path"]
    custom = tmp_path / "agent.toml"
    custom.write_text(Path(text).read_text().replace(
        "elevated_rhr_delta_bpm = 10", "elevated_rhr_delta_bpm = 25"))
    assert load_rules(custom).detection.elevated_rhr_delta_bpm == 25


def test_invalid_threshold_is_rejected(tmp_path):
    custom = tmp_path / "agent.toml"
    custom.write_text(Path(load_config()["_path"]).read_text().replace(
        "good_day_coverage_pct = 80", "good_day_coverage_pct = 180"))
    with pytest.raises(ValueError):
        load_rules(custom)
