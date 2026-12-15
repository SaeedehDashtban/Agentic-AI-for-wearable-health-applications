"""Knowledge tools K-1, K-2 (P2, ADR 0021): retrieval exposed as restricted, read-only tools.

- ``search_guidelines``: the shared collections (clinical_guidelines, agent_rules, platform_docs).
- ``get_patient_history``: this patient's earlier ACCEPTED weeks, through ``HistoryRetriever``.

Scope is never an argument. The patient id and week come from the patient-week loaded by code
(``WeekCache``, built from RunConfig in load_patient_week). The input schema has no ``patient_id``
field and forbids extra fields, so neither an LLM nor a bug can name another patient.
Granted only to the code nodes ``retrieve_context`` and ``relate_findings`` (registry grants).
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from agent.tools.base import Tool, ToolContext
from agent.tools.models import ToolError, ToolErrorCode

Collection = Literal["clinical_guidelines", "agent_rules", "platform_docs"]
RULE_ID = r"^R-[A-Z]+(-[A-Z]+)*-\d{2}$"


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class GuidelineQuery(_Strict):
    query: str = Field(min_length=3, max_length=300)
    k: int = Field(default=3, ge=1, le=10)
    collections: list[Collection] = Field(
        default_factory=lambda: ["clinical_guidelines", "agent_rules", "platform_docs"],
        min_length=1)
    rule_id: str | None = Field(default=None, pattern=RULE_ID,
                                description="only agent_rules chunks tagged with this rule")


class Passage(_Strict):
    ref_id: str
    collection: str
    title: str
    source: str
    section: str
    doc_version: int
    score: float
    text: str


class GuidelinePassages(_Strict):
    tool_call_id: str
    items: list[Passage]


class HistoryQuery(_Strict):
    query: str = Field(min_length=3, max_length=300)
    k: int = Field(default=3, ge=1, le=10)
    record_types: list[Literal["summary", "anomaly", "data_quality"]] | None = None
    rule_id: str | None = Field(default=None, pattern=RULE_ID)


class HistoryItem(_Strict):
    ref_id: str
    week: str
    record_type: str
    review_source: str
    score: float
    text: str


class HistoryRecords(_Strict):
    tool_call_id: str
    items: list[HistoryItem]


def _services(ctx: ToolContext):
    kb = ctx.knowledge
    if kb is None or not getattr(kb, "available", False):
        reason = getattr(kb, "reason", None) or "knowledge base not configured for this run"
        raise ToolError(ToolErrorCode.UNAVAILABLE, reason)
    if ctx.week is None:
        raise ToolError(ToolErrorCode.NO_DATA, "no patient-week loaded (scope unknown)")
    return kb


def search_guidelines(ctx: ToolContext, inp: GuidelineQuery) -> GuidelinePassages:
    kb = _services(ctx)
    hits = []
    for collection in dict.fromkeys(inp.collections):
        rule = inp.rule_id if collection == "agent_rules" else None
        hits += kb.search(collection, inp.query, inp.k, rule_id=rule,
                          on=ctx.week.end_utc.date())
    hits.sort(key=lambda h: (-h.score, h.id))
    return GuidelinePassages(tool_call_id=ctx.call_id, items=[
        Passage(ref_id=h.id, collection=h.metadata["collection"], title=h.metadata["title"],
                source=h.metadata["source"], section=h.metadata["section"],
                doc_version=int(h.metadata["version"]), score=round(h.score, 4), text=h.text)
        for h in hits[:inp.k]])


def get_patient_history(ctx: ToolContext, inp: HistoryQuery) -> HistoryRecords:
    from knowledge.history import HistoryScope

    kb = _services(ctx)
    week = ctx.week
    scope = HistoryScope(patient_id=week.patient_id, run_id=ctx.run_id or ctx.call_id,
                         before_week=f"{week.start_utc:%G-W%V}")    # only EARLIER weeks
    hits = kb.history.search(scope, inp.query, k=max(inp.k * 4, 12) if inp.rule_id else inp.k,
                             record_types=inp.record_types)
    if inp.rule_id:
        hits = [h for h in hits if f"|{inp.rule_id}|" in h.metadata.get("rule_ids", "")]
    return HistoryRecords(tool_call_id=ctx.call_id, items=[
        HistoryItem(ref_id=h.id, week=h.metadata["week"], record_type=h.metadata["record_type"],
                    review_source=h.metadata["review_source"], score=round(h.score, 4),
                    text=h.text)
        for h in hits[:inp.k]])


KNOWLEDGE_TOOLS = [
    Tool(
        name="search_guidelines",
        description=(
            "Search the curated knowledge base (clinical guidelines once approved, notes on the "
            "detection rules, and platform metric definitions). Returns passages with a citation "
            "id. Read-only; no patient data."),
        input_model=GuidelineQuery,
        output_model=GuidelinePassages,
        func=search_guidelines,
        kind="knowledge",
        source="knowledge base: shared collections",
    ),
    Tool(
        name="get_patient_history",
        description=(
            "Search THIS patient's earlier clinician-accepted weeks (summaries, anomalies, "
            "data-quality issues). The patient and week are fixed by the run, not arguments."),
        input_model=HistoryQuery,
        output_model=HistoryRecords,
        func=get_patient_history,
        kind="knowledge",
        source="knowledge base: patient_history (per patient)",
    ),
]
