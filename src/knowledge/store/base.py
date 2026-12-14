"""The VectorStore interface (ADR 0020). Retrieval, ingest and evaluation code depend only on this,
so Chroma can be replaced by pgvector without touching them.

Deliberately absent: any way to *list* collections. A caller must know the collection it may use
(for per-patient history, that name is derived from the run's patient id only;
knowledge-base.md §6).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

COLLECTION_NAME_RE = r"^[a-zA-Z0-9][a-zA-Z0-9._-]{1,510}[a-zA-Z0-9]$"


@dataclass(frozen=True)
class Record:
    id: str
    text: str
    vector: list[float]
    metadata: dict[str, str | int | float | bool]


@dataclass(frozen=True)
class Hit:
    id: str
    text: str
    score: float                    # cosine similarity, higher is better
    metadata: dict


@dataclass(frozen=True)
class DocState:
    """What the index currently holds for one document (used for idempotent re-ingestion)."""

    doc_id: str
    version: int
    doc_sha256: str
    file_sha256: str
    n_chunks: int


class VectorStore(Protocol):
    def upsert(self, collection: str, records: list[Record]) -> None: ...

    def delete_doc(self, collection: str, doc_id: str) -> int: ...

    def docs(self, collection: str) -> dict[str, DocState]: ...

    def count(self, collection: str) -> int: ...

    def query(self, collection: str, vector: list[float], k: int,
              where: dict | None = None) -> list[Hit]: ...

    def get_info(self, collection: str) -> dict: ...

    def set_info(self, collection: str, info: dict) -> None: ...

    def drop_collection(self, collection: str) -> None: ...
