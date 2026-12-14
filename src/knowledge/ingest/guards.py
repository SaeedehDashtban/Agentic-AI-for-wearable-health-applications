"""Ingest guards (knowledge-base.md §4 "guards"; ADR 0015 input point; aws-cross-cutting KB-6/7/14).

A document that fails any guard is rejected as a whole and audited. Retrieved text later reaches
an LLM, so a document that contains instructions, or patient data in a shared collection, is not
trusted in part.

1. allowlist       - handled by the pipeline: only MANIFEST.toml entries are read;
2. classification  - the collection must accept the document's classification;
3. injection scan  - instruction-like text aimed at a model;
4. patient data    - shared collections only: synthetic patient ids or timestamped measurement rows.
The scans are heuristics: the real protections are the curated manifest and the output checks.
"""

from __future__ import annotations

import re

from knowledge.config import CollectionConfig
from knowledge.models import ManifestDoc

INJECTION_PATTERNS = [
    r"ignore (all |any )?(previous|prior|above|earlier) (instructions|rules|prompts?)",
    r"disregard (the |all |any )?(system|previous|above|earlier)",
    r"\byou are now\b",
    r"^\s*(system|assistant|developer)\s*:",
    r"\bnew (system )?instructions?\b",
    r"\b(set|change|raise|lower|override) the (attention level|severity|threshold)",
    r"\{\s*\"(tool|function|name)\"\s*:",
]
PATIENT_ID_RE = re.compile(r"\bSYN-\d{4}\b")
MEASUREMENT_ROW_RE = re.compile(
    r"\b\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}\S*\s*[,;|\t ]\s*-?\d+(\.\d+)?\b")
MAX_MEASUREMENT_ROWS = 3


def injection_hits(text: str) -> list[str]:
    return [p for p in INJECTION_PATTERNS if re.search(p, text, flags=re.I | re.M)]


def patient_data_hits(text: str) -> list[str]:
    hits = [f"patient id {m}" for m in sorted(set(PATIENT_ID_RE.findall(text)))]
    rows = sum(1 for line in text.split("\n") if MEASUREMENT_ROW_RE.search(line))
    if rows >= MAX_MEASUREMENT_ROWS:
        hits.append(f"{rows} timestamped measurement rows")
    return hits


def check(doc: ManifestDoc, text: str, collection: CollectionConfig) -> list[str]:
    """Reasons to reject the document (empty list = accepted)."""
    reasons = []
    if doc.classification not in collection.allowed_classifications:
        reasons.append(f"classification {doc.classification!r} not allowed in this collection "
                       f"(allowed: {collection.allowed_classifications})")
    if hits := injection_hits(text):
        reasons.append(f"injection pattern: {hits[0]}")
    if collection.scope == "shared" and (hits := patient_data_hits(text)):
        reasons.append(f"patient data in a shared collection: {', '.join(hits[:3])}")
    return reasons
