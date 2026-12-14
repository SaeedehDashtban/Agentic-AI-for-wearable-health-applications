"""Minimal vector search over one collection, excluding expired documents by default."""

from __future__ import annotations

from datetime import date

from knowledge.embedding import Embedder
from knowledge.store.base import Hit, VectorStore


def search(store: VectorStore, embedder: Embedder, collection: str, query: str, k: int = 3, *,
           where: dict | None = None, on: date | None = None, include_expired: bool = False,
           min_score: float | None = None) -> list[Hit]:
    from knowledge.history import AccessDenied, is_history_collection

    if is_history_collection(collection):
        raise AccessDenied("patient history is only reachable through HistoryRetriever, "
                           "which enforces the run's patient_id")
    clauses = [where] if where else []
    if not include_expired:
        clauses.append({"review_by_int": {"$gte": int((on or date.today()).strftime("%Y%m%d"))}})
    clause = None if not clauses else clauses[0] if len(clauses) == 1 else {"$and": clauses}
    hits = store.query(collection, embedder.embed_query(query), k, where=clause)
    return [h for h in hits if min_score is None or h.score >= min_score]
