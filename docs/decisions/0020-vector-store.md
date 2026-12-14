# ADR 0020: Chroma (embedded) behind a VectorStore interface; pgvector as the next step

- **Status:** accepted by the student (2026-12-14); professor question Q8 (isolation) still open. Part of [knowledge-base.md](../architecture/knowledge-base.md) §7. Amends ADR 0012.

> **Amendment (2026-12-14, implementation, approved by the student):**
> - **Three modes**, selected by `[knowledge] store` in `agent.toml`, `KNOWLEDGE_STORE`, or `--store`:
>   - `persistent`: embedded, in `data/kb/chroma/`; the default;
>   - `http`: the `vectordb` service in `docker-compose.yml`, `chromadb/chroma:1.5.9` on `127.0.0.1:8001`, with a named volume;
>   - `ephemeral`: in-memory, for demos.
>
>   The image tag is pinned to the `chromadb` client version in `requirements.txt`. Embedded mode still needs no service.
> - **Index facts** (embedding model, dimension, chunker version, corpus version) are kept in a reserved `__info__` record per collection, excluded from queries and counts. Chroma collection metadata is not reliably updatable across versions.
> - **Telemetry:** the client is created with `anonymized_telemetry=False`.
> - **Tests** use one temporary persistent store per test: in-process ephemeral clients share state in Chroma 1.5.
> - **Interface** as decided, plus `docs()`, `count()`, `get_info()`/`set_info()` for idempotent re-ingestion and stale-index checks. There is still no way to list collections.

## Context
The store must:
- hold three shared collections and one collection per patient;
- filter on metadata (expiry, sensitivity, domains, rule ids, week);
- support upsert and delete by document;
- run locally without new infrastructure where possible;
- support "a patient's history is only retrievable in that patient's run" (knowledge-base.md §6).

The CLAUDE.md tech default is "Chroma (local) then optionally pgvector". The AWS guidance lists OpenSearch, Aurora PostgreSQL with pgvector and S3 Vectors as vector stores, and Bedrock Knowledge Bases as the managed RAG service (p. 35).

## Options
See the comparison table in knowledge-base.md §7. In short:
1. **Chroma (embedded `PersistentClient`):** in-process, with collections and metadata `where` filters. No database-level access control, so isolation would be enforced by our code.
2. **FAISS:** fast similarity search, but no metadata store or persistence model. We would write both, plus filtering.
3. **pgvector (PostgreSQL):**
   - SQL filters, and Postgres full-text search for hybrid retrieval;
   - **row-level security** can enforce per-patient isolation in the database itself;
   - needs a Postgres service, schema migrations and per-run database roles;
   - maps to Aurora PostgreSQL with pgvector on AWS.
4. **OpenSearch:** full-text + vector search (guidance p. 35), but a heavy server to run locally for a few hundred chunks.
5. **Bedrock Knowledge Bases:** managed and AWS-only. Not possible: no AWS account, and the data must stay local.

## Decision
- **Option 1, Chroma, embedded,** stored in `data/kb/` (gitignored, rebuildable from the corpus and the SQLite memory store).
- **Interface:** all access goes through a small interface in `src/knowledge/store/`:

  ```python
  class VectorStore(Protocol):
      def upsert(self, collection: str, chunks: list[Chunk], vectors: list[list[float]]) -> None: ...
      def delete_doc(self, collection: str, doc_id: str) -> None: ...
      def query(self, collection: str, vector: list[float], k: int,
                where: dict | None = None) -> list[Hit]: ...
      def drop_collection(self, collection: str) -> None: ...
  ```

  The retriever, ingest and evaluation code never import Chroma directly. A `PgVectorStore` can then replace it without touching callers.
- **Isolation:** one collection per patient (`patient_history__<id>`). There is no `list_collections` in the interface. The retriever derives the collection name only from `RunConfig.patient_id`, and the policy, metadata and guardrail checks of knowledge-base.md §6 back it up. A cross-patient query returning 0 records is a hard CI gate.
- **Hybrid search:** the BM25 leg runs in process (knowledge-base.md §5). It is not a feature we require of the store.

## Consequences
- **Positive:**
  - no new service: `pip install` and go, as the CLAUDE.md default intends;
  - collections and filters cover every need in the design;
  - the interface keeps the pgvector and AWS paths open.
- **Negative:**
  - **isolation is code-enforced, not database-enforced.** A bug in our retriever could in principle read another patient's collection. We mitigate with defence in depth and the gate test, and declare this limitation openly (professor question Q8);
  - Chroma's API has changed between versions, so the version is pinned, and only our interface wrapper touches it;
  - embedded mode is single-process, which is fine for one local user and a weekly batch.
- **Upgrade trigger:** move to pgvector with row-level security if the professor requires database-enforced isolation (Q8), or before any multi-user deployment.
- **AWS mapping:** Aurora PostgreSQL with pgvector, OpenSearch Service or S3 Vectors as stores; Bedrock Knowledge Bases as the managed alternative (guidance p. 35).
