"""Data models: manifest entries, loaded documents, chunks and their metadata
(knowledge-base.md §4)."""

from __future__ import annotations

import hashlib
import json
import tomllib
from datetime import date
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field, field_validator

from knowledge.config import Classification

DOC_ID_RE = r"^[a-z0-9][a-z0-9-]{1,62}[a-z0-9]$"


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


class ManifestDoc(BaseModel):
    """One allowlisted source document. Anything not listed in the manifest is never ingested."""

    model_config = ConfigDict(extra="forbid")
    doc_id: str = Field(pattern=DOC_ID_RE)
    file: str                                   # path relative to the collection folder
    title: str
    source: str                                 # citation: publisher / title / URL or file
    license: str
    classification: Classification
    version: int = Field(ge=1)                  # bump when the file's content changes
    date: date                                  # publication or last-edit date of the source
    review_by: date                             # after this date the doc is "expired" (excluded)
    rule_ids: list[str] = []
    flag_types: list[str] = []
    domains: list[str] = []

    @field_validator("file")
    @classmethod
    def _relative(cls, v: str) -> str:
        if v.startswith("/") or ".." in Path(v).parts:
            raise ValueError("file must be a relative path inside the collection folder")
        return v

    def fingerprint(self) -> str:
        """Hash of the manifest entry itself: a metadata-only change re-indexes the doc."""
        return sha256_text(json.dumps(self.model_dump(mode="json"), sort_keys=True))


class Manifest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    collection: str
    description: str = ""
    documents: list[ManifestDoc] = []

    @classmethod
    def load(cls, path: Path) -> Manifest:
        m = cls.model_validate(tomllib.loads(path.read_text(encoding="utf-8")))
        ids = [d.doc_id for d in m.documents]
        if len(ids) != len(set(ids)):
            raise ValueError(f"{path}: duplicate doc_id in manifest")
        return m


class LoadedDoc(BaseModel):
    doc_id: str
    format: str                                 # md | html | pdf
    text: str                                   # cleaned Markdown
    file_sha256: str                            # of the raw file bytes (lineage)
    warnings: list[str] = []


class Chunk(BaseModel):
    """One retrievable unit; ``text`` (heading path + body) is embedded, stored and quoted."""

    chunk_id: str                               # kb:<collection>/<doc_id>@<version>#<n>
    collection: str
    doc_id: str
    chunk_n: int
    section: str                                # heading path, e.g. "Title > Section"
    text: str
    n_tokens: int

    @property
    def sha256(self) -> str:
        return sha256_text(self.text)


def chunk_id(collection: str, doc_id: str, version: int, n: int) -> str:
    return f"kb:{collection}/{doc_id}@{version}#{n}"


def _join(values: list[str]) -> str:
    """Chroma metadata values are scalars: lists are stored '|'-delimited, with outer bars so a
    value can be matched exactly as '|R-HR-REST-01|'."""
    return "|" + "|".join(values) + "|" if values else ""


def chunk_metadata(chunk: Chunk, doc: ManifestDoc, *, doc_sha: str, file_sha: str,
                   chunker_version: str, embedding_model: str, patient_id: str = "",
                   week: str = "") -> dict[str, str | int]:
    """The metadata designed in knowledge-base.md §4 (all scalar, no None)."""
    return {
        "collection": chunk.collection,
        "doc_id": doc.doc_id,
        "chunk_n": chunk.chunk_n,
        "chunk_id": chunk.chunk_id,
        "title": doc.title,
        "source": doc.source,
        "license": doc.license,
        "section": chunk.section,
        "date": doc.date.isoformat(),
        "version": doc.version,
        "review_by": doc.review_by.isoformat(),
        "review_by_int": int(doc.review_by.strftime("%Y%m%d")),   # numeric, for $gte filters
        "patient_id": patient_id,
        "week": week,
        "sensitivity": doc.classification,
        "rule_ids": _join(doc.rule_ids),
        "flag_types": _join(doc.flag_types),
        "domains": _join(doc.domains),
        "sha256": chunk.sha256,
        "doc_sha256": doc_sha,
        "file_sha256": file_sha,
        "n_tokens": chunk.n_tokens,
        "chunker_version": chunker_version,
        "embedding_model": embedding_model,
    }


REQUIRED_METADATA = frozenset({
    "collection", "doc_id", "chunk_n", "chunk_id", "title", "source", "license", "section",
    "date", "version", "review_by", "review_by_int", "patient_id", "week", "sensitivity",
    "rule_ids", "flag_types", "domains", "sha256", "doc_sha256", "file_sha256", "n_tokens",
    "chunker_version", "embedding_model",
})
