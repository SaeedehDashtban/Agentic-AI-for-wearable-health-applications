from pathlib import Path

import pytest

from sandbox.generator import generate_cohort

ROOT = Path(__file__).resolve().parents[1]
COHORTS = ROOT / "sandbox" / "cohorts"


@pytest.fixture(scope="session")
def cohort_dir(tmp_path_factory) -> Path:  # shared by tests/sandbox and tests/agent
    """The default 10-patient cohort, generated fresh into a temp dir (never the repo).

    Current week only: the prior weeks are not needed here and would make every agent test read
    5x more data. The current week is identical with or without history (tests/sandbox)."""
    out = tmp_path_factory.mktemp("cohort")
    generate_cohort(COHORTS / "default.json", out, with_history=False)
    return out


@pytest.fixture(scope="session")
def history_cohort_dir(tmp_path_factory) -> Path:
    """The default cohort WITH its prior weeks (2026-W06..W09), for patient-history tests."""
    out = tmp_path_factory.mktemp("cohort_history")
    generate_cohort(COHORTS / "default.json", out)
    return out


@pytest.fixture(scope="session")
def local_client(cohort_dir):
    """Reads the generated cohort directly (no API server)."""
    from agent.tools.technohealth import LocalTechnohealthClient

    return LocalTechnohealthClient(cohort_dir)
