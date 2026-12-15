"""P2 nodes (architecture-v2 §3, ADR 0021): relate_findings and retrieve_context. Both are CODE.

- ``relate_findings``: cross-domain reasoning. Finds pairs of findings in different domains (or an
  anomaly and a data-quality issue) that overlap in time or fall on the same day. The relation is a
  fact computed from timestamps; no causal claim is made. For each relation it retrieves background
  through the restricted tools.
- ``retrieve_context``: anomaly explanation. For each anomaly and data-quality issue it retrieves
  rule notes / guidelines (``search_guidelines``) and, for anomalies, this patient's earlier
  accepted weeks with the same rule (``get_patient_history``).

Retrieval can never add, remove or change a flag, a severity or a number: these nodes only
attach references to existing items. If the knowledge base is unavailable, the run continues and
the report says so.
"""

from __future__ import annotations

from datetime import datetime

from agent import config
from agent.graph import RunContext
from agent.report.text import day_words, window_words
from agent.state import (
    AgentState,
    HistoryRef,
    KnowledgeContext,
    KnowledgeRef,
    Relation,
)
from agent.tools.models import ToolError

MAX_REFERENCES = 10
MAX_HISTORY = 6

TYPE_DOMAIN = {"HIGH_HR_AT_REST": "heart_rate", "LOW_HR_EPISODE": "heart_rate",
               "ELEVATED_RESTING_HR": "heart_rate", "POOR_SLEEP_STREAK": "sleep",
               "MISSED_MEDICATION": "medication", "LOW_ACTIVITY_DAY": "activity",
               "STRESS_EPISODE": "stress_eda"}
TYPE_WORDS = {"HIGH_HR_AT_REST": "high heart rate at rest", "LOW_HR_EPISODE": "low heart rate",
              "ELEVATED_RESTING_HR": "elevated resting heart rate",
              "POOR_SLEEP_STREAK": "poor sleep streak", "MISSED_MEDICATION": "missed medication",
              "LOW_ACTIVITY_DAY": "low activity day", "STRESS_EPISODE": "stress episode",
              "DATA_GAP": "data gap", "LOW_COVERAGE": "low coverage",
              "DATA_QUALITY_ISSUE": "artifact readings"}
DQ_RULE = {"DATA_GAP": "R-DQ-GAP-01", "LOW_COVERAGE": "R-DQ-GAP-01",
           "DATA_QUALITY_ISSUE": "R-DQ-ART-01"}


def _items(state: AgentState) -> list[tuple[str, str, str, datetime, datetime]]:
    """(id, domain, type, start, end) for anomalies and data-quality issues."""
    out = [(a.anomaly_id, TYPE_DOMAIN.get(a.type, a.type), a.type, a.start_utc, a.end_utc)
           for a in state.anomalies]
    if state.data_quality:
        out += [(i.issue_id, "data_quality", i.type, i.start_utc, i.end_utc)
                for i in state.data_quality.issues]
    return out


def _kb(ctx: RunContext):
    kb = getattr(ctx.registry, "knowledge", None) if ctx.registry else None
    if kb is None:
        return None, "knowledge base not configured for this run"
    return (kb, None) if kb.available else (None, kb.reason)


def _call(ctx: RunContext, node: str, tool: str, args: dict, calls: list, notes: list):
    try:
        res = ctx.registry.call(node, tool, args)
    except ToolError as err:
        if getattr(err, "record", None):
            calls.append(err.record)
        notes.append(f"{node}: {tool} {err.code.value}: {err}")
        return []
    calls.append(res.record)
    return res.output.items


def _add(kc: dict, target: str, items, notes: list) -> None:
    for it in items:
        if it.ref_id.startswith("hist:"):
            if it.ref_id not in kc["history"]:
                if len(kc["history"]) >= MAX_HISTORY:
                    continue
                kc["history"][it.ref_id] = HistoryRef(**it.model_dump())
        elif it.ref_id not in kc["references"]:
            if len(kc["references"]) >= MAX_REFERENCES:
                continue
            kc["references"][it.ref_id] = KnowledgeRef(**it.model_dump())
        kc["targets"].setdefault(target, [])
        if it.ref_id not in kc["targets"][target]:
            kc["targets"][target].append(it.ref_id)


def _context(state: AgentState) -> dict:
    k = state.knowledge
    return {"references": {r.ref_id: r for r in (k.references if k else [])},
            "history": {h.ref_id: h for h in (k.history if k else [])},
            "targets": {t: list(v) for t, v in (k.targets if k else {}).items()}}


def _finish(kc: dict, kb, status_reason: str | None) -> KnowledgeContext:
    return KnowledgeContext(
        status="ok" if kb else "unavailable", reason=status_reason,
        references=list(kc["references"].values()), history=list(kc["history"].values()),
        targets=kc["targets"], corpus_versions=dict(kb.corpus_versions) if kb else {})


def relate_findings(state: AgentState, ctx: RunContext) -> dict:
    items = _items(state)
    relations: list[Relation] = []
    for i, (id1, dom1, t1, s1, e1) in enumerate(items):
        for id2, dom2, t2, s2, e2 in items[i + 1:]:
            if dom1 == dom2 and "data_quality" not in (dom1, dom2):
                continue                                   # same clinical domain: not cross-domain
            if dom1 == dom2 == "data_quality":
                continue
            if s1 < e2 and s2 < e1:
                kind, how = "overlap", "overlap in time"
            elif s1.date() == s2.date():
                kind, how = "same_day", f"occur on the same day ({day_words(s1.date())})"
            else:
                continue
            facts = (f"{id1} ({TYPE_WORDS.get(t1, t1)}, {window_words(s1, e1)}) and "
                     f"{id2} ({TYPE_WORDS.get(t2, t2)}, {window_words(s2, e2)}) {how}.")
            relations.append(Relation(relation_id=f"R{len(relations) + 1}", ids=[id1, id2],
                                      kind=kind, facts=facts))
            if len(relations) >= config.MAX_RELATIONS:
                break
        if len(relations) >= config.MAX_RELATIONS:
            break
    kb, reason = _kb(ctx)
    kc, calls, notes = _context(state), [], []
    types = {it[0]: it[2] for it in items}
    if kb:
        for r in relations:
            words = " and ".join(TYPE_WORDS.get(types[x], types[x]) for x in r.ids)
            _add(kc, r.relation_id, _call(ctx, "relate_findings", "search_guidelines", {
                "query": f"{words}: how one finding can affect the other", "k": ctx.retrieval_k,
                "collections": ["clinical_guidelines", "agent_rules"]}, calls, notes), notes)
    ctx.audit.write("relate_findings", relations=[r.relation_id for r in relations],
                    knowledge=kb is not None, notes=notes[:5])
    return {"relations": relations, "knowledge": _finish(kc, kb, reason),
            "tool_calls": [*state.tool_calls, *calls]}


def retrieve_context(state: AgentState, ctx: RunContext) -> dict:
    kb, reason = _kb(ctx)
    kc, calls, notes = _context(state), [], []
    if kb:
        guidelines = "clinical_guidelines" in kb.corpus_versions  # skipped while it is empty
        for a in state.anomalies:
            words = TYPE_WORDS.get(a.type, a.type)
            _add(kc, a.anomaly_id, _call(ctx, "retrieve_context", "search_guidelines", {
                "query": f"{words} {a.rule_id}: what the rule checks and why it can fire",
                "k": ctx.retrieval_k, "collections": ["agent_rules"], "rule_id": a.rule_id},
                calls, notes),
                notes)
            if guidelines:
                _add(kc, a.anomaly_id, _call(ctx, "retrieve_context", "search_guidelines", {
                    "query": words, "k": ctx.retrieval_k, "collections": ["clinical_guidelines"]},
                    calls, notes), notes)
            if ctx.use_history:
                _add(kc, a.anomaly_id, _call(ctx, "retrieve_context", "get_patient_history", {
                    "query": f"{words} {a.rule_id}", "k": ctx.retrieval_k,
                    "record_types": ["anomaly"], "rule_id": a.rule_id}, calls, notes), notes)
        for i in (state.data_quality.issues if state.data_quality else []):
            rule = DQ_RULE.get(i.type)
            _add(kc, i.issue_id, _call(ctx, "retrieve_context", "search_guidelines", {
                "query": f"{TYPE_WORDS.get(i.type, i.type)} {rule}: why it matters", "k": 1,
                "collections": ["agent_rules"], "rule_id": rule}, calls, notes), notes)
    ctx.audit.write("retrieve_context", status="ok" if kb else "unavailable", reason=reason,
                    references=sorted(kc["references"]), history=sorted(kc["history"]),
                    notes=notes[:5])
    return {"knowledge": _finish(kc, kb, reason), "tool_calls": [*state.tool_calls, *calls]}
