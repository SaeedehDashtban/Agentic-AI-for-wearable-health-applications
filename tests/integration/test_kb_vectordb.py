"""Integration test: the knowledge base against the *running* Chroma server (docker compose).

Not part of the default test run or CI. Run with:
    docker compose up -d vectordb
    pytest -m integration tests/integration/test_kb_vectordb.py
"""

import uuid

import httpx
import pytest

from knowledge.embedding import HashEmbedder
from knowledge.store.base import Record
from knowledge.store.chroma import ChromaStore

pytestmark = pytest.mark.integration

HOST, PORT = "127.0.0.1", 8001


@pytest.fixture(scope="module")
def http_store():
    try:
        httpx.get(f"http://{HOST}:{PORT}/api/v2/heartbeat", timeout=3).raise_for_status()
    except httpx.HTTPError:
        pytest.skip("vectordb not running: docker compose up -d vectordb")
    return ChromaStore("http", host=HOST, port=PORT)


def test_http_store_roundtrip(http_store):
    name = f"it-{uuid.uuid4().hex[:8]}"            # never touches real collections
    emb = HashEmbedder()
    texts = ["missed medication logging gap", "high heart rate at rest"]
    recs = [Record(f"kb:{name}/d@1#{i}", t, v, {"doc_id": "d", "version": 1, "doc_sha256": "s",
                                                  "file_sha256": "f", "review_by_int": 20990101})
            for i, (t, v) in enumerate(zip(texts, emb.embed_passages(texts), strict=True), 1)]
    try:
        http_store.upsert(name, recs)
        http_store.set_info(name, {"embedding_model": emb.name, "dim": emb.dim})
        assert http_store.count(name) == 2
        hit = http_store.query(name, emb.embed_query("logging gap for medication"), k=1)[0]
        assert hit.id == f"kb:{name}/d@1#1"
        assert http_store.get_info(name)["embedding_model"] == emb.name
        assert http_store.delete_doc(name, "d") == 2 and http_store.count(name) == 0
    finally:
        http_store.drop_collection(name)
