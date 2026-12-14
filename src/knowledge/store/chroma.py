"""Chroma adapter (ADR 0020): persistent (local folder), http (docker compose ``vectordb``) or
ephemeral (in-memory, tests and demos).

- Collections use cosine distance; ``Hit.score`` = 1 - distance.
- We always pass our own vectors: Chroma's built-in embedding function is never used, so the model
  is controlled by ``knowledge.embedding`` (ADR 0019).
- Index-level facts (embedding model, chunker version, corpus version) are kept in a reserved
  ``__info__`` record per collection, because collection metadata cannot be changed for every
  setting across Chroma versions.
- Anonymized telemetry is switched off.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

from knowledge.store.base import COLLECTION_NAME_RE, DocState, Hit, Record

INFO_ID = "__info__"


class ChromaStore:
    def __init__(self, mode: str = "persistent", *, path: Path | None = None,
                 host: str = "127.0.0.1", port: int = 8001):
        import chromadb
        from chromadb.config import Settings

        settings = Settings(anonymized_telemetry=False, allow_reset=(mode == "ephemeral"))
        if mode == "persistent":
            if path is None:
                raise ValueError("persistent mode needs a path")
            path.mkdir(parents=True, exist_ok=True)
            self._client = chromadb.PersistentClient(path=str(path), settings=settings)
        elif mode == "http":
            self._client = chromadb.HttpClient(host=host, port=port, settings=settings)
        elif mode == "ephemeral":
            self._client = chromadb.EphemeralClient(settings=settings)
        else:
            raise ValueError(f"unknown store mode {mode!r}")
        self.mode = mode
        self._dim: dict[str, int] = {}

    # -- helpers --
    def _col(self, name: str):
        if not re.match(COLLECTION_NAME_RE, name):
            raise ValueError(f"invalid collection name {name!r}")
        return self._client.get_or_create_collection(
            name, configuration={"hnsw": {"space": "cosine"}}, embedding_function=None)

    def _existing(self, name: str):
        """Read paths: never create a collection as a side effect (None if absent)."""
        if not re.match(COLLECTION_NAME_RE, name):
            raise ValueError(f"invalid collection name {name!r}")
        try:
            return self._client.get_collection(name, embedding_function=None)
        except Exception:  # noqa: BLE001 - absent collection
            return None

    # -- interface --
    def upsert(self, collection: str, records: list[Record]) -> None:
        if not records:
            return
        col = self._col(collection)
        for i in range(0, len(records), 500):
            batch = records[i:i + 500]
            col.upsert(ids=[r.id for r in batch], documents=[r.text for r in batch],
                       embeddings=[r.vector for r in batch],
                       metadatas=[{**r.metadata, "kind": "chunk"} for r in batch])
        self._dim[collection] = len(records[0].vector)

    def delete_doc(self, collection: str, doc_id: str) -> int:
        col = self._existing(collection)
        if col is None:
            return 0
        ids = col.get(where={"doc_id": doc_id}, include=[])["ids"]
        if ids:
            col.delete(ids=ids)
        return len(ids)

    def docs(self, collection: str) -> dict[str, DocState]:
        col = self._existing(collection)
        if col is None:
            return {}
        got = col.get(where={"kind": "chunk"}, include=["metadatas"])
        states: dict[str, DocState] = {}
        for md in got["metadatas"] or []:
            d = md["doc_id"]
            prev = states.get(d)
            states[d] = DocState(d, int(md["version"]), md["doc_sha256"], md["file_sha256"],
                                 (prev.n_chunks if prev else 0) + 1)
        return states

    def count(self, collection: str) -> int:
        col = self._existing(collection)
        return 0 if col is None else len(col.get(where={"kind": "chunk"}, include=[])["ids"])

    def query(self, collection: str, vector: list[float], k: int,
              where: dict | None = None) -> list[Hit]:
        col = self._existing(collection)
        n = self.count(collection)
        if col is None or n == 0 or k <= 0:
            return []
        clause = {"kind": "chunk"} if not where else {"$and": [{"kind": "chunk"}, where]}
        res = col.query(query_embeddings=[vector], n_results=min(k, n), where=clause,
                        include=["documents", "metadatas", "distances"])
        return [Hit(id=i, text=doc, score=round(1.0 - dist, 6), metadata=md)
                for i, doc, md, dist in zip(res["ids"][0], res["documents"][0],
                                            res["metadatas"][0], res["distances"][0], strict=True)]

    def get_info(self, collection: str) -> dict:
        col = self._existing(collection)
        if col is None:
            return {}
        got = col.get(ids=[INFO_ID], include=["documents"])
        return json.loads(got["documents"][0]) if got["ids"] else {}

    def set_info(self, collection: str, info: dict) -> None:
        col = self._col(collection)
        dim = self._dim.get(collection) or int(info.get("dim", 0)) or 1
        # the info record needs a vector of the collection's dimension; it is excluded from queries
        col.upsert(ids=[INFO_ID], documents=[json.dumps(info, sort_keys=True)],
                   embeddings=[[0.0] * (dim - 1) + [1.0]], metadatas=[{"kind": "info"}])

    def drop_collection(self, collection: str) -> None:
        try:
            self._client.delete_collection(collection)
        except Exception:  # noqa: BLE001 - absent collection: nothing to drop
            pass
        self._dim.pop(collection, None)
