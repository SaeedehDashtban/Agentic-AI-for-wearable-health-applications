import json
from datetime import UTC, datetime
from pathlib import Path

import pytest

from sandbox.generator import CATALOGUE, GenerationError, PatientConfig, generate_cohort
from sandbox.generator.core import generate_patient

COHORTS = Path(__file__).resolve().parents[2] / "sandbox" / "cohorts"

START = datetime(2026, 3, 2, tzinfo=UTC)


def test_generation_is_deterministic(tmp_path):
    a, b = tmp_path / "a", tmp_path / "b"
    generate_cohort(COHORTS / "sample.json", a)
    generate_cohort(COHORTS / "sample.json", b)
    for f in sorted((a / "SYN-0009").iterdir()):
        assert f.read_bytes() == (b / "SYN-0009" / f.name).read_bytes(), f.name


def test_committed_sample_matches_generator(tmp_path):
    """The sample cohort in git must be exactly what the current generator produces."""
    committed = COHORTS.parents[1] / "data" / "synthetic" / "sample"
    if not committed.exists():
        pytest.skip("sample cohort not generated in this checkout")
    generate_cohort(COHORTS / "sample.json", tmp_path)
    for f in sorted((committed / "SYN-0009").iterdir()):
        assert f.read_bytes() == (tmp_path / "SYN-0009" / f.name).read_bytes(), f.name


def test_default_cohort_covers_every_event_type(cohort_dir):
    types = set()
    for pid in json.loads((cohort_dir / "manifest.json").read_text())["patients"]:
        types |= {lab["type"] for lab in json.loads((cohort_dir / pid / "labels.json").read_text())}
    assert types == set(CATALOGUE)


def test_labels_are_schema_valid_and_decoys_have_no_flag(cohort_dir):
    labels = json.loads((cohort_dir / "SYN-0010" / "labels.json").read_text())
    assert labels and all(lab["is_decoy"] and lab["expected_flag"] is None for lab in labels)
    tachy = json.loads((cohort_dir / "SYN-0002" / "labels.json").read_text())[0]
    assert tachy["expected_flag"] == "HIGH_HR_AT_REST"
    assert tachy["start_utc"] == "2026-03-05T14:00:00Z"


def test_ids_are_synthetic_and_no_personal_fields(cohort_dir):
    patient = json.loads((cohort_dir / "SYN-0001" / "patient.json").read_text())
    assert patient["patient_id"].startswith("SYN-")
    assert not {"name", "dob", "address", "email", "phone"} & set(patient)


def test_normal_patient_has_no_events_and_full_week(cohort_dir):
    assert json.loads((cohort_dir / "SYN-0001" / "labels.json").read_text()) == []
    sessions = (cohort_dir / "SYN-0001" / "sleep_sessions.csv").read_text().splitlines()
    assert len(sessions) == 1 + 7


def test_observation_volume_is_bounded(cohort_dir):
    rows = (cohort_dir / "SYN-0001" / "observations.csv").read_text().count("\n") - 1
    assert 35_000 < rows <= 4 * 7 * 1440  # 4 modalities x 1/min, minus charging gaps


def test_overlapping_events_rejected():
    pc = PatientConfig(
        "SYN-0100",
        seed=1,
        events=[
            {
                "type": "tachycardia_episode",
                "day": 1,
                "start_hour": 10,
                "duration_min": 60,
                "bpm": 150,
            },
            {"type": "stress_episode", "day": 1, "start_hour": 10.5, "duration_min": 30},
        ],
    )
    with pytest.raises(GenerationError, match="overlap"):
        generate_patient(pc, START)


def test_medication_events_need_medications():
    pc = PatientConfig(
        "SYN-0101",
        seed=1,
        events=[{"type": "missed_medication", "day": 1, "time": "08:00", "count": 2}],
    )
    with pytest.raises(GenerationError, match="has_medications"):
        generate_patient(pc, START)


def test_unknown_event_type_rejected():
    with pytest.raises(GenerationError, match="unknown event"):
        generate_patient(
            PatientConfig("SYN-0102", seed=1, events=[{"type": "alien", "day": 0}]), START
        )


def test_self_check_catches_invisible_event(monkeypatch):
    """If an anomaly were not actually injected, generation must fail loudly."""
    from sandbox.generator import core

    monkeypatch.setattr(core._Gen, "signal_anomalies", lambda self: None)
    pc = PatientConfig(
        "SYN-0103",
        seed=1,
        events=[
            {
                "type": "tachycardia_episode",
                "day": 1,
                "start_hour": 10,
                "duration_min": 60,
                "bpm": 150,
            }
        ],
    )
    with pytest.raises(GenerationError, match="self-check"):
        generate_patient(pc, START)
