# Vector store

`base.py`: the `VectorStore` interface (no way to list collections). `chroma.py`: the Chroma adapter (persistent, http or ephemeral; reads never create collections; telemetry off). pgvector would be a second adapter (ADR 0020).
