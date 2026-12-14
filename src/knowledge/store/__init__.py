"""Vector stores behind one interface (ADR 0020)."""

from __future__ import annotations

from knowledge.config import KnowledgeConfig
from knowledge.store.base import DocState, Hit, Record, VectorStore

__all__ = ["DocState", "Hit", "Record", "VectorStore", "make_store"]


def make_store(cfg: KnowledgeConfig, mode: str | None = None) -> VectorStore:
    from knowledge.store.chroma import ChromaStore

    mode = mode or cfg.store
    return ChromaStore(mode, path=cfg.store_path, host=cfg.store_host, port=cfg.store_port)
