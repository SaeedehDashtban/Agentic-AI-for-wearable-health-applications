# Knowledge base (Prototype 2)

- `config.py`: the `[knowledge]` section of `agent.toml`.
- `models.py`: manifest, chunks, metadata.
- `embedding.py`: fastembed, hash embedder, cache.
- `history.py`: `patient_history` records, `HistoryRetriever` (access control) and the backfill/sync/show CLI.
- `services.py`: per-run services and health check.
- Folders: `ingest/`, `store/`, `retrieval/`.

Design: [knowledge-base.md](../../docs/architecture/knowledge-base.md); ADRs 0012, 0018–0021.
