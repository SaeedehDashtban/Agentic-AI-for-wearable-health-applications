"""Node 7, write_narrative (design §2.5 #7). LLM. Writes ONLY the narrative fields (summary,
finding texts, questions) from report facts; never raw data (FR-4). On a retry it receives the
guardrail's structured feedback (M2 reflection with external feedback). Prompts are versioned
templates: agent.write_narrative / agent.revise_narrative."""

from __future__ import annotations

import copy
import json

from agent.graph import LLMUnavailable, RunContext
from agent.nodes._llm_json import parse_json_object
from agent.prompts import library as prompts
from agent.report.narrative import apply_narrative, extract_narrative
from agent.state import AgentState

NARRATIVE_KEYS = ("summary", "findings", "questions")
P2_KEYS = (*NARRATIVE_KEYS, "explanations", "relations")


def references_block(state: AgentState) -> str:
    """P2: retrieved passages and history records, quoted as DATA for the prompt (ADR 0015)."""
    from html import escape

    from agent.report.knowledge import body

    k = state.knowledge
    if k is None or k.status != "ok":
        return "(none)"
    out = [f'<reference id="{escape(r.ref_id)}" title="{escape(r.title)}" '
           f'section="{escape(r.section.split(" > ")[-1])}">'
           f"\n{body(r.text)}\n</reference>" for r in k.references]
    out += [f'<history id="{h.ref_id}" week="{h.week}" review="{h.review_source}">'
            f"\n{h.text}\n</history>" for h in k.history]
    return "\n".join(out) or "(none)"


def narrative_facts(state: AgentState) -> dict:
    """What the writer may use: the report's structured content + notable events + observations."""
    facts = copy.deepcopy(state.report)
    facts.pop("review", None)
    facts["provenance"] = {"run_id": facts["provenance"]["run_id"]}
    facts["notable_events"] = [{"event_id": n.event_id, "domain": n.domain,
                                "start_utc": n.start_utc.isoformat(),
                                "end_utc": n.end_utc.isoformat(),
                                "why_not_flagged": n.why_not_flagged} for n in state.notable_events]
    facts["observations_from_investigation"] = [o.model_dump() for o in state.observations]
    return facts


def write_narrative(state: AgentState, ctx: RunContext) -> dict:
    attempt = state.narrative_attempts + 1
    p2 = state.report.get("knowledge") is not None
    version, keys = (2, P2_KEYS) if p2 else (1, NARRATIVE_KEYS)  # pinned: P1 stays on v1
    extra = {"references": references_block(state)} if p2 else {}
    facts_json = json.dumps(narrative_facts(state), indent=1, default=str)
    retry_with_feedback = (state.guardrail is not None and not state.guardrail.passed
                           and state.narrative_source == "llm")
    if retry_with_feedback:
        issues = "\n".join(
            f"- [{i.check}] {i.location}: {i.message}" + (f" {i.fix_hint}" if i.fix_hint else "")
            for i in state.guardrail.issues)
        prompt = prompts.render("agent.revise_narrative", version, facts_json=facts_json,
                                draft_json=json.dumps(extract_narrative(state.report), indent=1),
                                issues=issues, max_questions=ctx.max_questions, **extra)
    else:
        note = ("" if attempt == 1 else
                f"Your previous reply was not a valid JSON object with keys "
                f"{', '.join(keys)}. Reply with that JSON object only.")
        if attempt > 1 and not p2:  # keep the P1 prompt text byte-identical
            note = ("Your previous reply was not a valid JSON object with keys summary, "
                    "findings, questions. Reply with that JSON object only.")
        prompt = prompts.render("agent.write_narrative", version, facts_json=facts_json,
                                max_questions=ctx.max_questions, note=note, **extra)
    try:
        reply = ctx.ask("write_narrative", prompt)
    except LLMUnavailable as exc:
        return {"narrative_attempts": attempt,
                "errors": [*state.errors, f"write_narrative: LLM unavailable ({exc}); "
                                          f"falling back to template narrative"]}
    models = [*state.llm_models_used, *([ctx.llm.calls[-1].model] if ctx.llm.calls else [])]
    obj = parse_json_object(reply)
    if not obj or not all(k in obj for k in keys):
        return {"narrative_attempts": attempt, "narrative_source": None,
                "llm_models_used": models,
                "errors": [*state.errors, f"write_narrative: attempt {attempt} returned no valid "
                                          f"narrative JSON"]}
    report = apply_narrative(state.report, obj)
    report["provenance"]["llm_models"] = sorted({m for m in models if m})
    return {"report": report, "narrative_attempts": attempt, "narrative_source": "llm",
            "llm_models_used": models}
