"""Ingest knowledge-base sources into the vector store.

    python -m knowledge.ingest --collection agent_rules
    python -m knowledge.ingest --all
    python -m knowledge.ingest --collection clinical_guidelines --rebuild  # model/chunker changed
    python -m knowledge.ingest --all --check            # read-only staleness check
    python -m knowledge.ingest --all --store http       # docker compose `vectordb`
    python -m knowledge.ingest --all --embedder hash    # offline, no model download

Exit codes: 0 ok; 1 documents rejected, or --check found a stale index; 2 usage/config error.
"""

from __future__ import annotations

import argparse
import sys

from knowledge.config import load_knowledge_config


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m knowledge.ingest",
                                 description="Ingest knowledge-base sources (data/kb_sources).")
    which = ap.add_mutually_exclusive_group(required=True)
    which.add_argument("--collection", help="collection name, e.g. clinical_guidelines")
    which.add_argument("--all", action="store_true", help="every configured shared collection")
    ap.add_argument("--rebuild", action="store_true",
                    help="drop and re-embed the collection (needed after a model/chunker change)")
    ap.add_argument("--check", action="store_true", help="read-only: report stale or expired docs")
    ap.add_argument("--store", choices=["persistent", "http", "ephemeral"])
    ap.add_argument("--embedder", choices=["fastembed", "hash"])
    ap.add_argument("--config",
                    help="agent.toml to use (default: AGENT_CONFIG or src/agent/agent.toml)")
    args = ap.parse_args(argv)

    cfg = load_knowledge_config(args.config)
    if args.embedder:
        cfg.embedder = args.embedder
    names = ([n for n, c in cfg.collections.items() if c.scope == "shared"] if args.all
             else [args.collection])
    try:
        for n in names:
            cfg.collection(n)
    except KeyError as exc:
        print(f"error: {exc.args[0]}", file=sys.stderr)
        return 2

    from knowledge.store import make_store

    store = make_store(cfg, args.store)
    if args.check:
        from knowledge.ingest.pipeline import check_collection

        stale = False
        for n in names:
            r = check_collection(cfg, n, store)
            stale |= r.stale
            status = "STALE" if r.stale else "up to date"
            print(f"{n}: {status}" + (f"; expired: {', '.join(r.expired)}" if r.expired else ""))
            for reason in r.reasons:
                print(f"  - {reason}")
        return 1 if stale else 0

    from knowledge.embedding import EmbeddingUnavailable, make_embedder
    from knowledge.ingest.chunker import Chunker
    from knowledge.ingest.pipeline import IncompatibleIndex, ingest_collection

    try:
        embedder = make_embedder(cfg.embedder, model=cfg.embedding_model,
                                 model_cache_dir=cfg.model_cache_dir,
                                 cache_path=cfg.embedding_cache,
                                 batch_size=cfg.embedding_batch_size)
    except EmbeddingUnavailable as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    chunker = Chunker(cfg.chunking, embedder.token_counter())
    print(f"embedder {embedder.name} · chunker {chunker.version} · store {args.store or cfg.store}")

    rejected = False
    for n in names:
        try:
            r = ingest_collection(cfg, n, store, embedder, chunker, rebuild=args.rebuild)
        except (IncompatibleIndex, FileNotFoundError, ValueError) as exc:
            print(f"{n}: error: {exc}", file=sys.stderr)
            return 2
        total_docs = len(r.added) + len(r.updated) + len(r.unchanged)
        print(f"{n}: {total_docs} docs indexed ({len(r.added)} added, {len(r.updated)} updated, "
              f"{len(r.unchanged)} unchanged, {len(r.removed)} removed, {len(r.rejected)} rejected)"
              f"; {r.chunks_written} chunks written, {r.chunks_total} in index; "
              f"corpus {r.corpus_version}")
        if total_docs == 0 and not r.rejected:
            print(f"  (no documents in {n}/MANIFEST.toml yet)")
        for doc_id, reason in r.rejected:
            print(f"  REJECTED {doc_id}: {reason}")
        for w in r.warnings:
            print(f"  warning: {w}")
        if r.expired:
            print(f"  expired (past review_by, excluded from search): {', '.join(r.expired)}")
        rejected |= bool(r.rejected)
    hits = getattr(embedder, "hits", None)
    if hits is not None:
        print(f"embedding cache: {embedder.hits} hits, {embedder.misses} computed")
    return 1 if rejected else 0


if __name__ == "__main__":
    raise SystemExit(main())
