"""Retrieval evaluation on the knowledge-base test set (eval/kb/retrieval_set.json).

    python -m agent_eval retrieval [--set eval/kb/retrieval_set.json]

For every question the retriever returns a ranked list (up to 10):
- shared questions: the union of the shared collections, merged by score (as ``search_guidelines``
  does without a rule filter), scored at document level: a hit counts if its document is expected;
- history questions: ``HistoryRetriever`` with the question's patient and ``before_week``, scored
  by record id.
Metrics: recall@1/3/5/10, MRR (first relevant rank within 10), by question kind and split.
Checks: the rejected week is never returned; the isolation question returns only the run's own
patient's records. Out-of-scope questions report their top score next to the answerable questions'
scores, so the score threshold (``min_score``, still 0) can be discussed. No threshold is applied.
"""

from __future__ import annotations

import json
import statistics
from dataclasses import dataclass, field
from pathlib import Path

KS = (1, 3, 5, 10)


def recall_at_k(ranked: list[str], expected: list[str], k: int) -> float:
    """1.0 if any expected item is in the top k, else 0.0 (per question)."""
    return 1.0 if set(ranked[:k]) & set(expected) else 0.0


def reciprocal_rank(ranked: list[str], expected: list[str], cutoff: int = 10) -> float:
    for i, item in enumerate(ranked[:cutoff], start=1):
        if item in expected:
            return 1.0 / i
    return 0.0


@dataclass
class QuestionResult:
    id: str
    kind: str
    split: str
    ranked: list[str]                      # doc ids (shared) or record ids (history)
    scores: list[float]
    expected: list[str] = field(default_factory=list)
    passed: bool | None = None             # for the check questions

    @property
    def first_relevant_score(self) -> float | None:
        for item, s in zip(self.ranked, self.scores, strict=False):
            if item in self.expected:
                return s
        return None


def shared_ranking(services, query: str, k: int = 10) -> tuple[list[str], list[float]]:
    from knowledge.services import SHARED_COLLECTIONS

    hits = []
    for col in SHARED_COLLECTIONS:
        hits += services.search(col, query, k)
    hits.sort(key=lambda h: (-h.score, h.id))
    docs, scores = [], []
    for h in hits:                          # document level: first (best) chunk per document
        d = h.metadata["doc_id"]
        if d not in docs:
            docs.append(d)
            scores.append(round(h.score, 4))
    return docs[:k], scores[:k]


def run_set(services, items: list[dict]) -> list[QuestionResult]:
    from knowledge.history import HistoryScope

    out = []
    for it in items:
        if it["kind"] in ("shared", "no_answer"):
            ranked, scores = shared_ranking(services, it["query"])
            out.append(QuestionResult(it["id"], it["kind"], it["split"], ranked, scores,
                                      it.get("expected_docs", [])))
            continue
        scope = HistoryScope(it["patient_id"], f"eval-{it['id']}", it["before_week"])
        hits = services.history.search(scope, it["query"], k=10)
        ranked, scores = [h.id for h in hits], [round(h.score, 4) for h in hits]
        r = QuestionResult(it["id"], it["kind"], it["split"], ranked, scores,
                           it.get("expected_ids", []))
        if it["kind"] == "rejected_week":
            r.passed = not any(f"/{it['forbidden_week']}/" in x for x in ranked)
        elif it["kind"] == "isolation":
            r.passed = all(x.startswith(f"hist:{it['patient_id']}/") for x in ranked)
        out.append(r)
    return out


def summarize(results: list[QuestionResult]) -> dict:
    def block(rs: list[QuestionResult]) -> dict:
        if not rs:
            return {}
        return {"n": len(rs), **{f"recall@{k}": round(statistics.mean(
            recall_at_k(r.ranked, r.expected, k) for r in rs), 3) for k in KS},
            "mrr": round(statistics.mean(reciprocal_rank(r.ranked, r.expected) for r in rs), 3)}

    answerable = [r for r in results if r.kind in ("shared", "history")]
    out = {"overall": block(answerable)}
    for kind in ("shared", "history"):
        for split in ("dev", "test", None):
            rs = [r for r in answerable if r.kind == kind and (split is None or r.split == split)]
            out[f"{kind}{'_' + split if split else ''}"] = block(rs)
    out["checks"] = {r.id: r.passed for r in results if r.passed is not None}
    out["misses"] = [{"id": r.id, "expected": r.expected, "top3": r.ranked[:3]}
                     for r in answerable if not recall_at_k(r.ranked, r.expected, 3)]
    # score separation: answerable (first relevant hit) vs out-of-scope (top hit)
    rel = [r.first_relevant_score for r in results if r.kind == "shared"
           and r.first_relevant_score is not None]
    na = [r.scores[0] for r in results if r.kind == "no_answer" and r.scores]
    dev_na = [r.scores[0] for r in results if r.kind == "no_answer" and r.split == "dev"
              and r.scores]
    out["scores"] = {
        "answerable_first_relevant": {"min": min(rel), "median": statistics.median(rel),
                                      "max": max(rel)} if rel else {},
        "no_answer_top": {r.id: r.scores[0] for r in results if r.kind == "no_answer"},
    }
    if dev_na and rel:
        cut = max(dev_na)
        kept = sum(s > cut for s in rel) / len(rel)
        out["scores"]["threshold_analysis"] = {
            "candidate_min_score_from_dev": cut,
            "share_of_answerable_kept": round(kept, 3),
            "no_answer_filtered_all_splits": all(s <= cut for s in na),
            "note": "Not applied. A cut-off that removes the dev out-of-scope questions would "
                    "also drop this share of answerable questions' first relevant hits."}
    return out


def evaluate(set_path: Path, services) -> tuple[list[QuestionResult], dict]:
    items = json.loads(Path(set_path).read_text())["items"]
    results = run_set(services, items)
    return results, summarize(results)
