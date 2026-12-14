"""Knowledge base for Prototype 2 (docs/architecture/knowledge-base.md; ADRs 0012, 0018-0020).

Ingestion: sources (MD/HTML/PDF) -> clean -> guards -> chunk -> embed -> metadata -> upsert.
Everything that touches a specific library sits behind a small interface, so it can be swapped:
``Embedder`` (fastembed | hash), ``VectorStore`` (Chroma today, pgvector later).
"""
