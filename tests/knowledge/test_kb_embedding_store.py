"""Embedding wrapper (batching, caching, determinism) and the Chroma adapter."""

import pytest

from knowledge.config import REPO_ROOT
from knowledge.embedding import CachedEmbedder, HashEmbedder, batched
from knowledge.store.base import Record
from knowledge.store.chroma import ChromaStore


class CountingEmbedder(HashEmbedder):
    def __init__(self):
        super().__init__()
        self.calls: list[int] = []

    def embed_passages(self, texts):
        self.calls.append(len(texts))
        return super().embed_passages(texts)


def test_hash_embedder_deterministic_and_normalized():
    e = HashEmbedder()
    a, b = e.embed_passages(["resting heart rate"])[0], e.embed_query("resting heart rate")
    assert a == b and len(a) == 384 and abs(sum(x * x for x in a) - 1) < 1e-9


def test_batched():
    assert [list(b) for b in batched(list("abcde"), 2)] == [["a", "b"], ["c", "d"], ["e"]]


def test_cache_embeds_each_text_once(tmp_path):
    inner = CountingEmbedder()
    cached = CachedEmbedder(inner, tmp_path / "c.sqlite")
    v1 = cached.embed_passages(["x one", "y two", "x one"])
    v2 = cached.embed_passages(["y two", "z three"])
    assert inner.calls == [2, 1]                       # duplicates and repeats are not re-embedded
    assert v1[0] == v1[2] and v1[1] == v2[0]
    assert (cached.hits, cached.misses) == (2, 3)
    again = CachedEmbedder(CountingEmbedder(), tmp_path / "c.sqlite")   # persists across runs
    again.embed_passages(["x one", "z three"])
    assert again.inner.calls == [] and again.hits == 2
    assert all(abs(a - b) < 1e-6 for a, b in zip(again.embed_passages(["x one"])[0], v1[0],
                                                 strict=True))


MODEL_DIR = REPO_ROOT / "data" / "kb" / "models"


@pytest.mark.skipif(not any(MODEL_DIR.glob("models--*bge-small*")),
                    reason="embedding model not downloaded (run python -m knowledge.ingest once)")
def test_fastembed_model_if_available(monkeypatch):
    monkeypatch.setenv("HF_HUB_OFFLINE", "1")          # never download inside tests
    from knowledge.embedding import FastEmbedEmbedder

    e = FastEmbedEmbedder("BAAI/bge-small-en-v1.5", MODEL_DIR, batch_size=2)
    vecs = e.embed_passages(["heart rate at rest", "missed medication", "sleep streak"])
    assert e.dim == 384 and len(vecs) == 3 and "bge-small" in e.name
    q = e.embed_query("logging gap for doses")
    sims = [sum(a * b for a, b in zip(q, v, strict=True)) for v in vecs]
    assert sims.index(max(sims)) == 1
    assert e.token_counter().count("resting heart rate") >= 3


# ---------------------------------------------------------------- store

def rec(i, doc="d1", version=1, vec=None):
    return Record(f"kb:c/{doc}@{version}#{i}", f"text {i} of {doc}", vec or [1.0, float(i), 0.0],
                  {"doc_id": doc, "version": version, "doc_sha256": f"sha-{doc}-{version}",
                   "file_sha256": f"f-{doc}", "review_by_int": 20990101})


@pytest.fixture
def chroma(tmp_path):
    return ChromaStore("persistent", path=tmp_path / "chroma")


def test_store_upsert_query_count_and_info(chroma):
    chroma.upsert("col-a", [rec(1), rec(2), rec(3, doc="d2")])
    chroma.set_info("col-a", {"embedding_model": "m", "dim": 3, "corpus_version": "v1"})
    assert chroma.count("col-a") == 3                                 # info record not counted
    hits = chroma.query("col-a", [1.0, 1.0, 0.0], k=10)
    assert len(hits) == 3 and hits[0].id == "kb:c/d1@1#1" and hits[0].score > hits[-1].score
    assert all(h.id != "__info__" for h in hits)
    assert chroma.get_info("col-a")["corpus_version"] == "v1"
    only_d2 = chroma.query("col-a", [1.0, 1.0, 0.0], k=10, where={"doc_id": "d2"})
    assert only_d2[0].id == "kb:c/d2@1#3"


def test_store_docs_and_delete_doc(chroma):
    chroma.upsert("col-b", [rec(1), rec(2), rec(1, doc="d2")])
    docs = chroma.docs("col-b")
    assert set(docs) == {"d1", "d2"} and docs["d1"].n_chunks == 2 and docs["d1"].version == 1
    assert chroma.delete_doc("col-b", "d1") == 2
    assert set(chroma.docs("col-b")) == {"d2"} and chroma.count("col-b") == 1


def test_store_upsert_is_idempotent_and_persistent(tmp_path):
    a = ChromaStore("persistent", path=tmp_path / "p")
    a.upsert("col-c", [rec(1), rec(2)])
    a.upsert("col-c", [rec(1), rec(2)])
    b = ChromaStore("persistent", path=tmp_path / "p")               # a new process would see this
    assert b.count("col-c") == 2


def test_store_rejects_bad_collection_names_and_has_no_listing(chroma):
    for bad in ("x", "../etc", "has space", "-leading"):
        with pytest.raises(ValueError):
            chroma.count(bad)
    assert not hasattr(chroma, "list_collections")                    # ADR 0020 / KB §6


def test_store_drop_and_empty_query(chroma):
    chroma.upsert("col-d", [rec(1)])
    chroma.drop_collection("col-d")
    assert chroma.count("col-d") == 0 and chroma.query("col-d", [1, 0, 0], k=3) == []
    chroma.drop_collection("never-existed")                           # no error


def test_telemetry_is_off():
    store = ChromaStore("ephemeral")
    assert store._client.get_settings().anonymized_telemetry is False


def test_reads_never_create_collections(chroma):
    """Querying a patient without history must not leave an empty collection behind."""
    assert chroma.query("patient_history__SYN-0101", [1.0, 0.0, 0.0], k=3) == []
    assert chroma.count("patient_history__SYN-0101") == 0
    assert chroma.docs("patient_history__SYN-0101") == {}
    assert chroma.get_info("patient_history__SYN-0101") == {}
    assert chroma.delete_doc("patient_history__SYN-0101", "2026-W09") == 0
    assert chroma._existing("patient_history__SYN-0101") is None
