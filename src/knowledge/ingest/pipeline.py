"""Idempotent, versioned ingestion of one collection.

Design: knowledge-base.md §4; requirements KB-3, KB-9, KB-10, KB-15.

Per run:
1. The index must have been built with the same embedding model and chunker version; otherwise
   only ``rebuild=True`` may proceed (vectors from different models are not comparable).
2. Every MANIFEST document is fingerprinted (file bytes + manifest entry):
   - unchanged             -> skipped (no re-embedding, no duplicate chunks);
   - changed               -> old chunks deleted, new chunks added (the file's content may only
                              change together with a higher ``version``: enforced);
   - fails a guard         -> rejected and audited; any older indexed version is removed, so the
                              index never serves content that no longer matches its source.
3. Documents removed from the MANIFEST are removed from the index.
4. ``LOCK.json`` (committed next to the manifest) records versions, file/doc/chunk hashes, the
   embedding model and chunker version, and a ``corpus_version`` hash. The same corpus version is
   stored in the index, so a stale index can be detected (``check_collection``).
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path

from knowledge.config import KnowledgeConfig
from knowledge.embedding import Embedder
from knowledge.ingest import guards
from knowledge.ingest.chunker import Chunker
from knowledge.ingest.loaders import UnsupportedFormat, load
from knowledge.models import Manifest, ManifestDoc, chunk_metadata, sha256_bytes, sha256_text
from knowledge.store.base import Record, VectorStore


class IncompatibleIndex(RuntimeError):
    pass


@dataclass
class IngestReport:
    collection: str
    added: list[str] = field(default_factory=list)
    updated: list[str] = field(default_factory=list)
    unchanged: list[str] = field(default_factory=list)
    removed: list[str] = field(default_factory=list)
    rejected: list[tuple[str, str]] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    expired: list[str] = field(default_factory=list)
    chunks_written: int = 0
    chunks_total: int = 0
    corpus_version: str = ""


def collection_dir(cfg: KnowledgeConfig, collection: str) -> Path:
    return cfg.sources_dir / collection


def doc_fingerprint(doc: ManifestDoc, file_sha: str) -> str:
    return sha256_text(f"{file_sha}:{doc.fingerprint()}")


def corpus_version(lock_docs: dict) -> str:
    return sha256_text(json.dumps(lock_docs, sort_keys=True))[:16]


def _audit(cfg: KnowledgeConfig, event: str, **fields) -> None:
    cfg.audit_log.parent.mkdir(parents=True, exist_ok=True)
    with cfg.audit_log.open("a", encoding="utf-8") as f:
        f.write(json.dumps({"ts": datetime.now().astimezone().isoformat(timespec="seconds"),
                            "event": event, **fields}) + "\n")


def ingest_collection(cfg: KnowledgeConfig, collection: str, store: VectorStore,
                      embedder: Embedder, chunker: Chunker, *, rebuild: bool = False,
                      today: date | None = None) -> IngestReport:
    col_cfg = cfg.collection(collection)
    folder = collection_dir(cfg, collection)
    manifest_path = folder / "MANIFEST.toml"
    if not manifest_path.exists():
        raise FileNotFoundError(f"{manifest_path} not found")
    manifest = Manifest.load(manifest_path)
    if manifest.collection != collection:
        raise ValueError(f"{manifest_path}: declares collection {manifest.collection!r}")
    report = IngestReport(collection)
    today = today or date.today()

    info = store.get_info(collection)
    if info and not rebuild and (info.get("embedding_model") != embedder.name
                                 or info.get("chunker_version") != chunker.version):
        raise IncompatibleIndex(
            f"index for {collection!r} was built with {info.get('embedding_model')} / "
            f"{info.get('chunker_version')}, now {embedder.name} / {chunker.version}: "
            "re-run with --rebuild (re-embeds everything)")
    if rebuild:
        store.drop_collection(collection)
    indexed = store.docs(collection)
    lock_docs: dict[str, dict] = {}

    for doc in manifest.documents:
        path = folder / doc.file
        try:
            if not path.is_file():
                raise FileNotFoundError(f"file {doc.file} not found")
            if not path.resolve().is_relative_to(folder.resolve()):   # e.g. a symlink (R13)
                raise FileNotFoundError(f"file {doc.file} resolves outside the collection")
            loaded = load(path, doc.doc_id)
        except (FileNotFoundError, UnsupportedFormat, UnicodeDecodeError) as exc:
            _reject(cfg, report, store, collection, doc.doc_id, str(exc), indexed)
            continue
        fp = doc_fingerprint(doc, loaded.file_sha256)
        prev = indexed.get(doc.doc_id)
        if prev and prev.file_sha256 != loaded.file_sha256 and doc.version <= prev.version:
            _reject(cfg, report, store, collection, doc.doc_id,
                    f"content changed but version not bumped (indexed v{prev.version}, "
                    f"manifest v{doc.version})", indexed, keep_old=True)
            lock_docs[doc.doc_id] = _previous_lock(folder, doc.doc_id)
            continue
        if reasons := guards.check(doc, loaded.text, col_cfg):
            _reject(cfg, report, store, collection, doc.doc_id, "; ".join(reasons), indexed)
            continue
        report.warnings += [f"{doc.doc_id}: {w}" for w in loaded.warnings]
        if doc.review_by < today:
            report.expired.append(doc.doc_id)

        result = chunker.chunk(loaded.text, title=doc.title, collection=collection,
                               doc_id=doc.doc_id, version=doc.version)
        report.warnings += [f"{doc.doc_id}: {w}" for w in result.warnings]
        lock_docs[doc.doc_id] = {
            "version": doc.version, "file": doc.file, "file_sha256": loaded.file_sha256,
            "doc_sha256": fp, "chunks": {c.chunk_id: c.sha256 for c in result.chunks}}
        if prev and prev.doc_sha256 == fp and prev.n_chunks == len(result.chunks):
            report.unchanged.append(doc.doc_id)
            continue
        if not result.chunks:
            _reject(cfg, report, store, collection, doc.doc_id, "no text to index", indexed)
            lock_docs.pop(doc.doc_id)
            continue
        vectors = embedder.embed_passages([c.text for c in result.chunks])
        records = [Record(c.chunk_id, c.text, v, chunk_metadata(
            c, doc, doc_sha=fp, file_sha=loaded.file_sha256, chunker_version=chunker.version,
            embedding_model=embedder.name)) for c, v in zip(result.chunks, vectors, strict=True)]
        if prev:
            store.delete_doc(collection, doc.doc_id)
        store.upsert(collection, records)
        (report.updated if prev else report.added).append(doc.doc_id)
        report.chunks_written += len(records)
        _audit(cfg, "kb_ingest", collection=collection, doc_id=doc.doc_id, version=doc.version,
               doc_sha256=fp, chunk_ids=[c.chunk_id for c in result.chunks],
               embedding_model=embedder.name, chunker_version=chunker.version)

    for doc_id in sorted(set(indexed) - {d.doc_id for d in manifest.documents}):
        store.delete_doc(collection, doc_id)
        report.removed.append(doc_id)
        _audit(cfg, "kb_remove", collection=collection, doc_id=doc_id, reason="not in MANIFEST")

    report.corpus_version = corpus_version(lock_docs)
    lock = {"collection": collection, "embedding_model": embedder.name,
            "chunker_version": chunker.version, "corpus_version": report.corpus_version,
            "documents": dict(sorted(lock_docs.items()))}
    (folder / "LOCK.json").write_text(json.dumps(lock, indent=2) + "\n", encoding="utf-8")
    store.set_info(collection, {"embedding_model": embedder.name, "dim": embedder.dim,
                                "chunker_version": chunker.version,
                                "corpus_version": report.corpus_version})
    report.chunks_total = store.count(collection)
    return report


def _previous_lock(folder: Path, doc_id: str) -> dict:
    lock_path = folder / "LOCK.json"
    if lock_path.exists():
        return json.loads(lock_path.read_text())["documents"].get(doc_id, {})
    return {}


def _reject(cfg, report, store, collection, doc_id, reason, indexed, keep_old=False) -> None:
    report.rejected.append((doc_id, reason))
    removed_old = False
    if doc_id in indexed and not keep_old:
        store.delete_doc(collection, doc_id)
        removed_old = True
    _audit(cfg, "kb_reject", collection=collection, doc_id=doc_id, reason=reason,
           removed_previous_version=removed_old)


@dataclass
class CheckReport:
    collection: str
    stale: bool
    reasons: list[str]
    expired: list[str]


def check_collection(cfg: KnowledgeConfig, collection: str, store: VectorStore,
                     today: date | None = None) -> CheckReport:
    """Read-only: is the index in step with LOCK.json and the sources, and what has expired?"""
    folder = collection_dir(cfg, collection)
    reasons: list[str] = []
    lock_path = folder / "LOCK.json"
    lock = json.loads(lock_path.read_text()) if lock_path.exists() else None
    info = store.get_info(collection)
    manifest = Manifest.load(folder / "MANIFEST.toml")
    if lock is None:
        reasons.append("no LOCK.json: never ingested")
    elif info.get("corpus_version") != lock["corpus_version"]:
        reasons.append(f"index corpus version {info.get('corpus_version')} != LOCK "
                       f"{lock['corpus_version']}")
    if lock:
        for doc in manifest.documents:
            entry = lock["documents"].get(doc.doc_id)
            path = folder / doc.file
            if entry is None:
                reasons.append(f"{doc.doc_id}: in MANIFEST but not in LOCK")
            elif not path.is_file() or sha256_bytes(path.read_bytes()) != entry.get("file_sha256"):
                reasons.append(f"{doc.doc_id}: source file changed since last ingest")
            elif entry.get("version") != doc.version:
                reasons.append(f"{doc.doc_id}: manifest version changed since last ingest")
        extra = set(lock["documents"]) - {d.doc_id for d in manifest.documents}
        reasons += [f"{d}: in LOCK but removed from MANIFEST" for d in sorted(extra)]
    today = today or date.today()
    expired = [d.doc_id for d in manifest.documents if d.review_by < today]
    return CheckReport(collection, bool(reasons), reasons, expired)

