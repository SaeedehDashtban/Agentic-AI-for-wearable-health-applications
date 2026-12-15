"""scripts/demo.sh runs end to end, offline, without touching the repo's data.

The script runs with --setup against a temporary agent.toml: hash embedder, a copy of the seed
corpus (its LOCK files would otherwise be rewritten), and store, memory, cohort and output all
in tmp. So the test needs no model download, network, Docker or Gemini."""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "demo.sh"

pytestmark = pytest.mark.skipif(shutil.which("bash") is None, reason="needs bash")


def _set(toml: str, section: str, key: str, value: str) -> str:
    """Replace `key = ...` inside [section] (first match after the header)."""
    head = toml.index(f"[{section}]\n")
    m = re.compile(rf"^{key}\s*=.*$", re.M).search(toml, head)
    assert m, (section, key)
    return toml[:m.start()] + f"{key} = {value}" + toml[m.end():]


@pytest.fixture(scope="module")
def demo_env(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("demo")
    sources = tmp / "kb_sources"
    shutil.copytree(ROOT / "data" / "kb_sources", sources)
    for lock in sources.glob("*/LOCK.json"):
        lock.unlink()                      # the hash embedder must not be judged against them
    toml = (ROOT / "src" / "agent" / "agent.toml").read_text(encoding="utf-8")
    for section, key, value in [
        ("memory", "path", tmp / "memory.db"),
        ("knowledge", "sources_dir", sources),
        ("knowledge", "audit_log", tmp / "kb" / "audit.jsonl"),
        ("knowledge", "embedder", "hash"),
        ("knowledge", "model_cache_dir", tmp / "kb" / "models"),
        ("knowledge", "embedding_cache", tmp / "kb" / "cache.sqlite"),
        ("knowledge", "store", "persistent"),
        ("knowledge", "store_path", tmp / "kb" / "chroma"),
    ]:
        toml = _set(toml, section, key, f'"{value}"')
    cfg = tmp / "agent.toml"
    cfg.write_text(toml, encoding="utf-8")
    env = {k: v for k, v in os.environ.items()
           if k not in {"LLM_PROVIDER", "LLM_MODEL", "AGENT_MODE", "KNOWLEDGE_STORE",
                        "KNOWLEDGE_EMBEDDER", "GEMINI_API_KEY"}}
    env.update(AGENT_CONFIG=str(cfg), PYTHON=sys.executable)
    return tmp, env


def _demo(demo_env, *args: str) -> subprocess.CompletedProcess:
    tmp, env = demo_env
    return subprocess.run(
        ["bash", str(SCRIPT), "--cohort", str(tmp / "cohort"), "--out", str(tmp / "out"),
         "--no-pause", "--no-open", *args],
        cwd=ROOT, env=env, capture_output=True, text=True, timeout=600)


def test_script_syntax():
    assert subprocess.run(["bash", "-n", str(SCRIPT)]).returncode == 0


def test_demo_without_setup_stops_with_a_hint(demo_env):
    r = _demo(demo_env)
    assert r.returncode == 1
    assert "Run with --setup" in r.stderr


def test_demo_runs_end_to_end(demo_env):
    tmp, _ = demo_env
    locks = {p: p.read_bytes() for p in (ROOT / "data" / "kb_sources").glob("*/LOCK.json")}
    r = _demo(demo_env, "--setup", "--llm", "mock")
    assert r.returncode == 0, r.stdout + r.stderr
    out = r.stdout
    # 1. P1 report lists the patient's flags
    assert "HIGH_HR_AT_REST" in out and "MISSED_MEDICATION" in out
    # 2. P2 report: cited background, with an earlier week from this patient's history
    assert "## Background and context (cited)" in out
    assert "[Patient history, 2026-W08]" in out
    # 3. trace viewer + retrieval audit lines
    p2_runs = list((tmp / "out" / "p2").glob("run-*"))
    assert len(p2_runs) == 1 and (p2_runs[0] / "trace" / "trace.html").is_file()
    assert "search_guidelines" in out and "patient_history__SYN-0009" in out
    # 4. comparison table and the invariant
    assert "Cited explanations" in out and "Retrievals" in out
    assert "Flags identical in P1 and P2: YES" in out
    # the repo's committed LOCK files were not rewritten by the hash-embedder ingest
    assert locks and all(p.read_bytes() == b for p, b in locks.items())


def test_demo_rejects_a_network_llm(demo_env):
    r = _demo(demo_env, "--llm", "gemini")
    assert r.returncode == 2 and "never needs a network" in r.stderr
