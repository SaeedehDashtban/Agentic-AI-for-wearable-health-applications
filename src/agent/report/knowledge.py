"""P2 report section ``knowledge`` (ADR 0021): references, history, explanations, relations;
citation rendering as [source, section]; and the guardrail checks for cited / uncited claims.

Citations are written as machine-checkable ids, ``[kb:<collection>/<doc>@<v>#<n>]`` or
``[hist:<patient>/<week>/<record>]``, and rendered for readers as ``[<source title>, <section>]``
or ``[Patient history, <week>]``. The JSON keeps the ids, so every citation can be checked.

Rules enforced here (guardrail):
- kb_citations  : every cited id must be one retrieved in THIS run; hist ids must be this patient's;
- uncited_claim : every sentence of an explanation must cite a source; in all other narrative text,
                  a sentence that copies retrieved guideline text (8-word overlap) or uses guideline
                  language ("according to", "is defined as", ...) must cite;
- kb_numbers    : numbers in a cited sentence must appear in the cited sources or in the report's
                  own facts.
"""

from __future__ import annotations

import re

from agent.state import GuardrailIssue, KnowledgeContext

CITE_RE = re.compile(r"\[((?:kb|hist):[^\]\s]+)\]")
FINDING_ID_RE = re.compile(r"\b(A\d+|DQ\d+)\b")
# Split after sentence punctuation, unless a citation follows (it belongs to that sentence), and
# after a citation that ends a sentence. Without the second rule, "Fact. [kb:x] Uncited claim."
# was one "cited" sentence (found by the P2 evaluation tests, 2026-12-14).
SENTENCE_SPLIT = re.compile(
    r"(?<=[.!?])\s+(?!\[(?:kb|hist):)|(?<=\])\s+(?=[A-Z0-9\"'(])")
GUIDELINE_MARKERS = re.compile(
    r"\b(according to|guidelines?|is defined as|are defined as|normal range|typically|"
    r"is considered|are considered|clinically)\b", re.I)
SHINGLE = 8


def sentences(text: str) -> list[str]:
    return [s for s in SENTENCE_SPLIT.split(text.strip()) if s.strip()]


def body(ref_text: str) -> str:
    """A shared-collection chunk is 'heading path\\n\\nbody': the body only."""
    return ref_text.split("\n\n", 1)[1] if "\n\n" in ref_text else ref_text


def first_sentence(text: str) -> str:
    parts = sentences(" ".join(text.split()))
    return parts[0] if parts else ""


# ---------------------------------------------------------------- building the section

def section_from_state(knowledge: KnowledgeContext, relations) -> dict:
    """The report's ``knowledge`` section with template texts (used as-is when the LLM is off,
    and as the deterministic fallback)."""
    refs = {r.ref_id: r for r in knowledge.references}
    hist = {h.ref_id: h for h in knowledge.history}
    explanations = []
    for target, ids in knowledge.targets.items():
        if target.startswith("R"):
            continue
        text = template_explanation(ids, refs, hist)
        if text:
            explanations.append({"target": target, "text": text, "citations": cites(text)})
    rels = []
    for r in relations:
        text = template_relation(r.facts, knowledge.targets.get(r.relation_id, []), refs)
        rels.append({"relation_id": r.relation_id, "ids": list(r.ids), "kind": r.kind,
                     "facts": r.facts, "text": text, "citations": cites(text)})
    return {
        "status": knowledge.status,
        # clinician-facing text only; the technical reason is in the audit log and the run
        # summary (review R8)
        "reason": None if knowledge.status == "ok" else
        "The reference library was not available for this run; background notes are omitted.",
        "corpus_versions": dict(knowledge.corpus_versions),
        "references": [{"ref_id": r.ref_id, "collection": r.collection, "title": r.title,
                        "source": r.source, "section": r.section.split(" > ")[-1],
                        "doc_version": r.doc_version} for r in knowledge.references],
        "history": [{"ref_id": h.ref_id, "week": h.week, "record_type": h.record_type,
                     "review_source": h.review_source} for h in knowledge.history],
        "explanations": explanations,
        "relations": rels,
    }


def template_explanation(ids: list[str], refs: dict, hist: dict) -> str:
    parts = []
    for rid in ids:
        if rid in refs:
            s = first_sentence(body(refs[rid].text))
            if s:
                parts.append(f"{s} [{rid}]")
        elif rid in hist:
            h = hist[rid]
            line = h.text.split("\n", 1)[1] if "\n" in h.text else h.text
            s = first_sentence(line)
            sim = " (simulated review)" if h.review_source == "simulated" else ""
            if s:
                parts.append(f"Earlier reviewed week {h.week}{sim}: {s} [{rid}]")
    return " ".join(parts)


def template_relation(facts: str, ids: list[str], refs: dict) -> str:
    extra = [f"{first_sentence(body(refs[r].text))} [{r}]" for r in ids[:1] if r in refs]
    return " ".join([facts, *extra])


def cites(text: str) -> list[str]:
    return list(dict.fromkeys(CITE_RE.findall(text)))


# ---------------------------------------------------------------- narrative in / out

def extract_texts(report: dict) -> dict:
    k = report.get("knowledge") or {}
    return {"explanations": {e["target"]: e["text"] for e in k.get("explanations", [])},
            "relations": {r["relation_id"]: r["text"] for r in k.get("relations", [])}}


def apply_texts(report: dict, narrative: dict) -> None:
    """In place: replace explanation / relation texts (structure stays owned by code)."""
    k = report.get("knowledge")
    if not k:
        return
    expl = narrative.get("explanations") or {}
    for e in k["explanations"]:
        if isinstance(expl.get(e["target"]), str):
            e["text"] = expl[e["target"]]
            e["citations"] = cites(e["text"])
    rels = narrative.get("relations") or {}
    for r in k["relations"]:
        if isinstance(rels.get(r["relation_id"]), str):
            r["text"] = rels[r["relation_id"]]
            r["citations"] = cites(r["text"])


# ---------------------------------------------------------------- rendering

def label(ref_id: str, report: dict) -> str:
    k = report.get("knowledge") or {}
    for r in k.get("references", []):
        if r["ref_id"] == ref_id:
            return f"[{r['title']}, {r['section']}]"
    for h in k.get("history", []):
        if h["ref_id"] == ref_id:
            return f"[Patient history, {h['week']}]"
    return f"[unresolved: {ref_id}]"


def render_citations(text: str, report: dict) -> str:
    return CITE_RE.sub(lambda m: label(m.group(1), report), text)


# ---------------------------------------------------------------- guardrail

def _issue(check, location, message, hint=None) -> GuardrailIssue:
    return GuardrailIssue(check=check, kind="narrative", location=location, message=message,
                          fix_hint=hint)


def _shingles(text: str) -> set[tuple[str, ...]]:
    words = re.findall(r"[a-z0-9]+", CITE_RE.sub(" ", text).lower())
    return {tuple(words[i:i + SHINGLE]) for i in range(len(words) - SHINGLE + 1)}


def _data_shingles(report: dict) -> set[tuple[str, ...]]:
    from agent.report.narrative import fallback_narrative

    narrative = fallback_narrative(report, limit=10)
    texts = [narrative["summary"], *narrative["findings"].values(),
             *(q["question"] for q in narrative["questions"])]
    for a in report["anomalies"]:
        texts += [a["description"], *(e["statement"] for e in a["evidence"]),
                  a.get("data_quality_caveat") or ""]
    texts += [i["impact"] for i in report["data_quality"]]
    return set().union(*(_shingles(t) for t in texts if t))


def check_knowledge(report: dict, knowledge: KnowledgeContext | None, facts,
                    check_text) -> list[GuardrailIssue]:
    """All P2 narrative checks. ``check_text`` is the P1 checker for uncited sentences."""
    from agent.report.checks import ID_RE, NUM_RE

    k = report.get("knowledge")
    if not k:
        return []
    texts = {r.ref_id: r.text for r in (knowledge.references if knowledge else [])}
    texts |= {h.ref_id: h.text for h in (knowledge.history if knowledge else [])}
    pid = report["patient"]["patient_id"]
    guideline_shingles = set().union(*(_shingles(body(r.text)) for r in
                                       (knowledge.references if knowledge else []))) \
        if knowledge and knowledge.references else set()
    # Wording that code generates from THIS week's data is not a guideline claim, even when a
    # rule note describes the same situation in the same words ("2 consecutive scheduled doses
    # have no intake record"): exempt the code-generated narrative and structured texts.
    guideline_shingles -= _data_shingles(report)
    issues: list[GuardrailIssue] = []

    def check_cited(sentence: str, loc: str, source_only: bool = False) -> None:
        """``source_only`` (explanations): numbers must come from the cited sources, so a
        sentence cannot attribute this week's values to a guideline (review R7)."""
        ids = CITE_RE.findall(sentence)
        for cid in ids:
            if cid not in texts:
                issues.append(_issue("kb_citations", loc,
                                     f"{cid} was not retrieved in this run",
                                     "cite only ids from the <references> block"))
            elif cid.startswith("hist:") and not cid.startswith(f"hist:{pid}/"):
                issues.append(_issue("kb_citations", loc, f"{cid} is another patient's record"))
        sources = " ".join(texts.get(c, "") for c in ids)
        src_nums = {float(m.group(1)) for m in NUM_RE.finditer(ID_RE.sub(" ", sources))}
        plain = CITE_RE.sub(" ", sentence)
        for m in NUM_RE.finditer(ID_RE.sub(" ", plain)):
            written = m.group(1)
            if float(written) in src_nums or (not source_only and facts.matches(written)):
                continue
            issues.append(_issue("kb_numbers", loc,
                                 f"number {written} is not in the cited source(s)"
                                 + ("" if source_only else " or the report facts")))

    def check_uncited(sentence: str, loc: str) -> None:
        m = GUIDELINE_MARKERS.search(sentence)
        if m:
            issues.append(_issue("uncited_claim", loc,
                                 f"guideline-style statement without a citation ({m.group(0)!r})",
                                 "cite the passage it comes from as [kb:...], or remove it"))
        elif _shingles(sentence) & guideline_shingles:
            issues.append(_issue("uncited_claim", loc,
                                 "sentence repeats retrieved guideline text without a citation",
                                 "add the [kb:...] citation of that passage"))

    for i, e in enumerate(k.get("explanations", [])):
        loc = f"knowledge.explanations[{i}]"
        for s in sentences(e["text"]):
            if CITE_RE.search(s):
                check_cited(s, loc, source_only=True)
            else:
                issues.append(_issue("uncited_claim", loc,
                                     "every sentence of an explanation must cite a source",
                                     "add the [kb:...] or [hist:...] citation, or remove it"))
    for i, r in enumerate(k.get("relations", [])):
        loc = f"knowledge.relations[{i}]"
        for s in sentences(r["text"]):
            if CITE_RE.search(s):
                check_cited(s, loc)
            elif not FINDING_ID_RE.search(s):
                issues.append(_issue("uncited_claim", loc,
                                     "a relation sentence must name the findings (A1, DQ1, ...) "
                                     "or cite a source"))
            else:
                issues += check_text(s, loc, facts)
                check_uncited(s, loc)
    # all other narrative text: no uncited guideline claims; citations must resolve
    others = [("overview.summary", report["overview"]["summary"])]
    others += [(f"domains.{d['domain']}.findings[{j}].text", f["text"])
               for d in report["domains"] for j, f in enumerate(d["findings"])]
    others += [(f"questions[{j}]", q["question"])
               for j, q in enumerate(report["questions_for_clinician"])]
    for loc, text in others:
        for s in sentences(text):
            if CITE_RE.search(s):
                check_cited(s, loc)
            else:
                check_uncited(s, loc)
    return issues
