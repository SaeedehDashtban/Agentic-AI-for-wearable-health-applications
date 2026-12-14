"""Embedding wrapper (ADR 0019): one interface, a real local model, a test stand-in, and a cache.

- ``FastEmbedEmbedder``: ``BAAI/bge-small-en-v1.5`` through ``fastembed`` (ONNX, CPU, no PyTorch).
  Passages and queries are embedded differently (the model's retrieval instruction is applied to
  queries only). The model id *and* the downloaded revision form ``name``, recorded with every
  chunk and in the LOCK, so vectors from different models are never mixed.
- ``HashEmbedder``: deterministic hashed bag-of-words for offline tests (CLAUDE.md rule 5).
- ``CachedEmbedder``: SQLite cache keyed by (embedder name, text sha256), so unchanged chunks are
  never embedded twice, even after the vector store is rebuilt.
Batching: texts are embedded ``batch_size`` at a time to bound memory.
"""

from __future__ import annotations

import array
import hashlib
import math
import re
import sqlite3
from collections.abc import Iterator, Sequence
from pathlib import Path
from typing import Protocol

from knowledge.ingest.chunker import ApproxTokenCounter, ModelTokenCounter, TokenCounter
from knowledge.models import sha256_text


class Embedder(Protocol):
    name: str
    dim: int

    def embed_passages(self, texts: Sequence[str]) -> list[list[float]]: ...

    def embed_query(self, text: str) -> list[float]: ...

    def token_counter(self) -> TokenCounter: ...


def batched(items: Sequence[str], size: int) -> Iterator[Sequence[str]]:
    for i in range(0, len(items), size):
        yield items[i:i + size]


class EmbeddingUnavailable(RuntimeError):
    pass


class FastEmbedEmbedder:
    def __init__(self, model: str, cache_dir: Path, batch_size: int = 32):
        try:
            from fastembed import TextEmbedding
        except ImportError as exc:  # pragma: no cover
            raise EmbeddingUnavailable(
                "fastembed is not installed: pip install -r requirements.txt") from exc
        cache_dir.mkdir(parents=True, exist_ok=True)
        try:
            self._model = TextEmbedding(model, cache_dir=str(cache_dir))
        except Exception as exc:  # network or download failure: stop, never switch models
            raise EmbeddingUnavailable(
                f"could not load embedding model {model!r} (first use downloads it into "
                f"{cache_dir}): {exc}") from exc
        self.model = model
        self.batch_size = batch_size
        self._cache_dir = cache_dir
        self._tokenizer_json, revision = self._locate_files()
        self.name = f"{model}@{revision}"
        self.dim = len(self.embed_query("dimension probe"))

    def _locate_files(self) -> tuple[Path | None, str]:
        """The tokenizer.json and snapshot revision of the downloaded model (HF cache layout)."""
        for tok in sorted(self._cache_dir.glob("models--*/snapshots/*/tokenizer.json")):
            repo = tok.parents[2].name.removeprefix("models--").replace("--", "/").lower()
            if self.model.split("/")[-1].lower() in repo:
                return tok, f"{repo}:{tok.parent.name[:12]}"
        return None, "unknown-revision"

    def embed_passages(self, texts: Sequence[str]) -> list[list[float]]:
        out: list[list[float]] = []
        for batch in batched(texts, self.batch_size):
            out.extend(v.tolist() for v in self._model.passage_embed(list(batch),
                                                                     batch_size=self.batch_size))
        return out

    def embed_query(self, text: str) -> list[float]:
        return next(iter(self._model.query_embed(text))).tolist()

    def token_counter(self) -> TokenCounter:
        if self._tokenizer_json is None:
            return ApproxTokenCounter()
        return ModelTokenCounter(self._tokenizer_json, name=f"tok:{self.name}")


class HashEmbedder:
    """Deterministic, dependency-free vectors: each word and word pair adds to a hashed bucket."""

    def __init__(self, dim: int = 384):
        self.dim = dim
        self.name = f"hash-bow-v1-{dim}"

    def _vec(self, text: str) -> list[float]:
        words = re.findall(r"[a-z0-9]+", text.lower())
        vec = [0.0] * self.dim
        for tok in words + [f"{a}_{b}" for a, b in zip(words, words[1:], strict=False)]:
            vec[int(hashlib.md5(tok.encode()).hexdigest(), 16) % self.dim] += 1.0
        norm = math.sqrt(sum(v * v for v in vec)) or 1.0
        return [v / norm for v in vec]

    def embed_passages(self, texts: Sequence[str]) -> list[list[float]]:
        return [self._vec(t) for t in texts]

    def embed_query(self, text: str) -> list[float]:
        return self._vec(text)

    def token_counter(self) -> TokenCounter:
        return ApproxTokenCounter()


class CachedEmbedder:
    """Wraps an embedder with a persistent (name, sha256(text)) -> vector cache."""

    def __init__(self, inner: Embedder, path: Path):
        self.inner = inner
        self.name, self.dim = inner.name, inner.dim
        path.parent.mkdir(parents=True, exist_ok=True)
        self._db = sqlite3.connect(path)
        self._db.execute("CREATE TABLE IF NOT EXISTS vectors (model TEXT NOT NULL,"
                         " sha TEXT NOT NULL, vec BLOB NOT NULL, PRIMARY KEY (model, sha))")
        self.hits = self.misses = 0

    def embed_passages(self, texts: Sequence[str]) -> list[list[float]]:
        shas = [sha256_text(t) for t in texts]
        found: dict[str, list[float]] = {}
        for batch in batched(shas, 500):
            marks = ",".join("?" * len(batch))
            rows = self._db.execute(
                f"SELECT sha, vec FROM vectors WHERE model = ? AND sha IN ({marks})",
                [self.name, *batch]).fetchall()
            found.update({sha: array.array("f", blob).tolist() for sha, blob in rows})
        missing = list(dict.fromkeys(i for i, s in enumerate(shas) if s not in found))
        todo = {shas[i]: texts[i] for i in missing}
        if todo:
            # round-trip through float32 (what the cache and Chroma store), so a vector is
            # identical whether it was just computed or read back from the cache
            vectors = [array.array("f", v).tolist()
                       for v in self.inner.embed_passages(list(todo.values()))]
            with self._db:
                self._db.executemany(
                    "INSERT OR REPLACE INTO vectors (model, sha, vec) VALUES (?, ?, ?)",
                    [(self.name, sha, array.array("f", v).tobytes())
                     for sha, v in zip(todo, vectors, strict=True)])
            found.update(dict(zip(todo, vectors, strict=True)))
        self.misses += len(todo)
        self.hits += len(texts) - len(todo)
        return [found[s] for s in shas]

    def embed_query(self, text: str) -> list[float]:
        return self.inner.embed_query(text)

    def token_counter(self) -> TokenCounter:
        return self.inner.token_counter()

    def close(self) -> None:
        self._db.close()


def make_embedder(kind: str, *, model: str, model_cache_dir: Path, cache_path: Path | None,
                  batch_size: int) -> Embedder:
    inner: Embedder = (HashEmbedder() if kind == "hash"
                       else FastEmbedEmbedder(model, model_cache_dir, batch_size))
    return CachedEmbedder(inner, cache_path) if cache_path else inner
