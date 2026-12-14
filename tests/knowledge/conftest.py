"""Fixtures for knowledge-base tests (helpers live in kb_helpers.py)."""

from __future__ import annotations

import shutil

import pytest
from kb_helpers import SEED, make_cfg

from knowledge.config import KnowledgeConfig
from knowledge.embedding import CachedEmbedder, HashEmbedder
from knowledge.ingest.chunker import Chunker
from knowledge.store.chroma import ChromaStore


@pytest.fixture
def cfg(tmp_path) -> KnowledgeConfig:
    c = make_cfg(tmp_path)
    shutil.copytree(SEED, c.sources_dir)            # a private copy of the committed seed corpus
    for lock in c.sources_dir.glob("*/LOCK.json"):
        lock.unlink()
    return c


@pytest.fixture
def store(cfg) -> ChromaStore:
    return ChromaStore("persistent", path=cfg.store_path)


@pytest.fixture
def embedder(cfg) -> CachedEmbedder:
    return CachedEmbedder(HashEmbedder(), cfg.embedding_cache)


@pytest.fixture
def chunker(cfg) -> Chunker:
    return Chunker(cfg.chunking)
