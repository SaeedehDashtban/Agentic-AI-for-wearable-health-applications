"""Smoke test: confirms the test runner and project layout are wired up."""

from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def test_repo_layout_exists() -> None:
    for folder in ("src/agent", "src/knowledge", "sandbox", "data/synthetic", "eval", "docs"):
        assert (ROOT / folder).is_dir(), f"missing folder: {folder}"
