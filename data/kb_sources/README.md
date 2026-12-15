# Knowledge-base sources

One folder per collection: `agent_rules/`, `platform_docs/` and `clinical_guidelines/`.

- Each folder has a `MANIFEST.toml`, the **allowlist**: only listed files are ingested. Each entry records source, licence, classification, version and `review_by`.
- Each folder also has a `LOCK.json`, written by ingest: file, document and chunk hashes, the embedding model and chunker version.
- The collection folders deliberately contain **only** corpus files: tests check each folder against its manifest file by file. That's why this README sits here and not inside them.
- `clinical_guidelines/` is empty until the supervisor chooses sources (Q1). Its source files are gitignored until licences are confirmed.

Ingest with `python -m knowledge.ingest --all`. Design: [knowledge-base.md](../../docs/architecture/knowledge-base.md).
