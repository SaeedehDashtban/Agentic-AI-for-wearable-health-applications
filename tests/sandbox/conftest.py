from pathlib import Path

import pytest

from sandbox.generator import generate_cohort

ROOT = Path(__file__).resolve().parents[2]
COHORTS = ROOT / "sandbox" / "cohorts"


@pytest.fixture(scope="session")
def cohort_dir(tmp_path_factory) -> Path:
    """The default 10-patient cohort, generated fresh into a temp dir (never the repo)."""
    out = tmp_path_factory.mktemp("cohort")
    generate_cohort(COHORTS / "default.json", out)
    return out
