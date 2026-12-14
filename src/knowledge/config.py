"""Knowledge-base settings: the ``[knowledge]`` section of ``agent.toml``
(ADR 0011: one config file).

Environment overrides: ``KNOWLEDGE_EMBEDDER`` (fastembed | hash), ``KNOWLEDGE_STORE``
(persistent | http | ephemeral), ``KNOWLEDGE_SOURCES_DIR``. Relative paths are resolved against the
repository root, so the CLI works from any directory.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

REPO_ROOT = Path(__file__).resolve().parents[2]

Classification = Literal["public", "internal", "confidential"]


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ChunkingConfig(_Strict):
    version: str
    max_tokens: int = Field(ge=64, le=512)            # the model reads at most 512 tokens
    min_split_tokens: int = Field(ge=32)
    overlap_tokens: int = Field(ge=0, le=128)


class CollectionConfig(_Strict):
    scope: Literal["shared", "per_patient"]
    allowed_classifications: list[Classification]


class KnowledgeConfig(_Strict):
    sources_dir: Path
    audit_log: Path
    embedder: Literal["fastembed", "hash"]
    embedding_model: str
    embedding_batch_size: int = Field(ge=1, le=1024)
    model_cache_dir: Path
    embedding_cache: Path
    store: Literal["persistent", "http", "ephemeral"]
    store_path: Path
    store_host: str
    store_port: int
    min_score: float = Field(default=0.0, ge=-1.0, le=1.0)
    chunking: ChunkingConfig
    collections: dict[str, CollectionConfig]

    def collection(self, name: str) -> CollectionConfig:
        if name not in self.collections:
            raise KeyError(f"unknown collection {name!r}; configured: {sorted(self.collections)}")
        return self.collections[name]


def _resolve(p: Path) -> Path:
    return p if p.is_absolute() else REPO_ROOT / p


def load_knowledge_config(path: str | os.PathLike | None = None) -> KnowledgeConfig:
    from agent.config import load_config  # the same file and precedence as the agent

    raw = dict(load_config(path)["knowledge"])
    raw["embedder"] = os.getenv("KNOWLEDGE_EMBEDDER") or raw["embedder"]
    raw["store"] = os.getenv("KNOWLEDGE_STORE") or raw["store"]
    raw["sources_dir"] = os.getenv("KNOWLEDGE_SOURCES_DIR") or raw["sources_dir"]
    cfg = KnowledgeConfig.model_validate(raw)
    for name in ("sources_dir", "audit_log", "model_cache_dir", "embedding_cache", "store_path"):
        setattr(cfg, name, _resolve(getattr(cfg, name)))
    return cfg
