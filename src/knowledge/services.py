"""Knowledge services for one agent run (P2, ADR 0021): the store, the embedder, the patient-history
retriever and a one-time health check of the index.

The agent never touches these directly: it calls the restricted tools ``search_guidelines`` and
``get_patient_history`` (src/agent/tools/knowledge_tools.py), which use this object.

If the index is missing or stale, or the embedding model cannot be loaded, ``status`` is
"unavailable" with a reason; the run continues without references and the report says so.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

from knowledge.config import KnowledgeConfig, load_knowledge_config
from knowledge.embedding import Embedder
from knowledge.history import HistoryRetriever
from knowledge.retrieval import search
from knowledge.store.base import Hit, VectorStore

SHARED_COLLECTIONS = ("clinical_guidelines", "agent_rules", "platform_docs")


@dataclass
class KnowledgeServices:
    store: VectorStore | None
    embedder: Embedder | None
    history: HistoryRetriever | None
    status: str = "ok"                                   # ok | unavailable
    reason: str | None = None
    min_score: float = 0.0
    corpus_versions: dict[str, str] = field(default_factory=dict)

    @property
    def available(self) -> bool:
        return self.status == "ok"

    def search(self, collection: str, query: str, k: int, rule_id: str | None = None,
               on: date | None = None) -> list[Hit]:
        """Shared-collection search; with ``rule_id``, only chunks tagged with that rule.
        ``on``: the date expiry is judged against: the report week, so a run is reproducible
        (review R9)."""
        fetch = k if rule_id is None else max(4 * k, 12)
        hits = search(self.store, self.embedder, collection, query, fetch, on=on,
                      min_score=self.min_score)
        if rule_id is not None:
            hits = [h for h in hits if f"|{rule_id}|" in h.metadata.get("rule_ids", "")]
        return hits[:k]


def unavailable(reason: str) -> KnowledgeServices:
    return KnowledgeServices(None, None, None, status="unavailable", reason=reason)


def build_knowledge_services(cfg: KnowledgeConfig | None = None, *,
                             store: VectorStore | None = None, embedder: Embedder | None = None,
                             audit_log: Path | None = None) -> KnowledgeServices:
    """Open the index and check it. Never raises: problems become status 'unavailable'."""
    from knowledge.ingest.pipeline import check_collection
    from knowledge.models import Manifest

    try:
        cfg = cfg or load_knowledge_config()
        if store is None:
            from knowledge.store import make_store

            store = make_store(cfg)
        if embedder is None:
            from knowledge.embedding import make_embedder

            embedder = make_embedder(cfg.embedder, model=cfg.embedding_model,
                                     model_cache_dir=cfg.model_cache_dir,
                                     cache_path=cfg.embedding_cache,
                                     batch_size=cfg.embedding_batch_size)
    except Exception as exc:  # noqa: BLE001 - a run must not crash because the KB is absent
        return unavailable(f"knowledge base could not be opened ({type(exc).__name__}: {exc})")
    problems: list[str] = []
    versions: dict[str, str] = {}
    for name in SHARED_COLLECTIONS:
        if name not in cfg.collections:
            continue
        manifest = Manifest.load(cfg.sources_dir / name / "MANIFEST.toml")
        if not manifest.documents:
            continue                                     # e.g. clinical_guidelines until Q1
        try:
            check = check_collection(cfg, name, store)
            info = store.get_info(name)
        except Exception as exc:  # noqa: BLE001
            problems.append(f"{name}: {type(exc).__name__}: {exc}")
            continue
        if check.stale:
            problems.append(f"{name}: index stale or missing ({check.reasons[0]}); run "
                            "`python -m knowledge.ingest --all`")
        elif info.get("embedding_model") != embedder.name:
            problems.append(f"{name}: indexed with {info.get('embedding_model')}, "
                            f"run uses {embedder.name}")
        else:
            versions[name] = info.get("corpus_version", "")
    if problems:
        return KnowledgeServices(None, None, None, status="unavailable",
                                 reason="; ".join(problems))
    return KnowledgeServices(store, embedder, HistoryRetriever(store, embedder, audit_log),
                             min_score=cfg.min_score, corpus_versions=versions)
