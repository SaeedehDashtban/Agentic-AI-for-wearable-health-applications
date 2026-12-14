"""CLI: python -m knowledge.ingest (offline: hash embedder, temp config and folders)."""

import re
import shutil

import pytest
from kb_helpers import SEED

from agent.config import DEFAULT_CONFIG
from knowledge.ingest.__main__ import main


@pytest.fixture
def config_file(tmp_path):
    """A copy of agent.toml whose [knowledge] paths point into tmp_path."""
    sources = tmp_path / "kb_sources"
    shutil.copytree(SEED, sources)
    for lock in sources.glob("*/LOCK.json"):
        lock.unlink()
    text = DEFAULT_CONFIG.read_text()
    for key, value in {"sources_dir": sources, "audit_log": tmp_path / "kb/audit.jsonl",
                       "embedding_cache": tmp_path / "kb/cache.sqlite",
                       "store_path": tmp_path / "kb/chroma", "model_cache_dir": tmp_path / "kb/m",
                       "embedder": "hash", "store": "persistent"}.items():
        text, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{value}"', text)
        assert n == 1, key
    cfg = tmp_path / "agent.toml"
    cfg.write_text(text)
    return cfg


def test_ingest_one_collection_then_idempotent(config_file, capsys, monkeypatch):
    monkeypatch.delenv("KNOWLEDGE_EMBEDDER", raising=False)
    monkeypatch.delenv("KNOWLEDGE_STORE", raising=False)
    monkeypatch.delenv("KNOWLEDGE_SOURCES_DIR", raising=False)
    assert main(["--collection", "agent_rules", "--config", str(config_file)]) == 0
    out = capsys.readouterr().out
    assert "agent_rules: 10 docs indexed (10 added" in out and "hash-bow-v1" in out
    assert main(["--collection", "agent_rules", "--config", str(config_file)]) == 0
    assert "10 unchanged" in capsys.readouterr().out
    assert main(["--collection", "agent_rules", "--check", "--config", str(config_file)]) == 0
    assert "agent_rules: up to date" in capsys.readouterr().out


def test_clinical_guidelines_empty_is_ok(config_file, capsys):
    assert main(["--collection", "clinical_guidelines", "--config", str(config_file)]) == 0
    assert "no documents in clinical_guidelines/MANIFEST.toml yet" in capsys.readouterr().out


def test_unknown_collection_and_stale_check_exit_codes(config_file, capsys):
    assert main(["--collection", "nope", "--config", str(config_file)]) == 2
    assert main(["--collection", "platform_docs", "--check", "--config", str(config_file)]) == 1
    assert "never ingested" in capsys.readouterr().out
