# Ingestion

`python -m knowledge.ingest --collection X | --all [--rebuild] [--check] [--store] [--embedder]`.

- `loaders.py`: MD, HTML and PDF.
- `clean.py`: cleaning.
- `guards.py`: allowlist, classification, injection and patient-data scans.
- `chunker.py`: heading-aware chunking, ADR 0018.
- `pipeline.py`: idempotent, versioned upserts, LOCK and stale check.
