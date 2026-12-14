"""Retrieval. Week 8 provides vector-only ``search``; hybrid BM25 + RRF, query construction from
agent state and the ``retrieve_context`` node come in week 9 (architecture-v2 §5)."""

from knowledge.retrieval.search import search

__all__ = ["search"]
