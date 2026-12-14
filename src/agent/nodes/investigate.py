"""Node 5, investigate (design §2.5 #5): M3 tool use with bounded autonomy.

The LLM sees facts only (no raw rows) and the tools its node is granted (P1: get_signal_window).
It requests tools with a provider-neutral JSON protocol; code validates (registry allowlist,
schema, scope, budget) and executes them from the loaded week. It returns cross-domain
observations and questions that must cite existing ids. It can NEVER change anomalies.
Failure: LLM unavailable / malformed replies -> empty observations; questions fall back to
templates in assemble_report.
"""

from __future__ import annotations

import json

from agent.graph import LLMUnavailable, RunContext
from agent.nodes._llm_json import parse_json_object
from agent.prompts import library as prompts
from agent.state import AgentState, CrossDomainObservation, Question
from agent.tools import ToolError

NODE = "investigate"
MAX_MALFORMED = 2


def _facts(state: AgentState) -> dict:
    return {
        "anomalies": [{"anomaly_id": a.anomaly_id, "type": a.type, "severity": a.severity,
                       "start_utc": a.start_utc.isoformat(), "end_utc": a.end_utc.isoformat(),
                       "description": a.description,
                       "evidence": [e.statement for e in a.evidence]} for a in state.anomalies],
        "notable_events": [{"event_id": n.event_id, "start_utc": n.start_utc.isoformat(),
                            "end_utc": n.end_utc.isoformat(), "why": n.why_not_flagged}
                           for n in state.notable_events],
        "data_quality": [{"issue_id": i.issue_id, "type": i.type, "impact": i.impact}
                         for i in state.data_quality.issues],
        "metrics": {d: [m.model_dump(exclude={"evidence_ref"}) for m in r.metrics]
                    for d, r in state.domain_results.items()},
    }


def investigate(state: AgentState, ctx: RunContext) -> dict:
    reg, cfg = ctx.registry, state.config
    first = len(reg.records)
    budget = cfg.max_tool_calls
    ids = ({a.anomaly_id for a in state.anomalies} | {n.event_id for n in state.notable_events}
           | {i.issue_id for i in state.data_quality.issues})
    facts_json = json.dumps(_facts(state), indent=1)
    tools_json = json.dumps(reg.llm_specs(NODE), indent=1)
    allowed = f"{cfg.window_start.isoformat()} to {cfg.window_end.isoformat()}"
    transcript: list[dict] = []
    errors = list(state.errors)
    models = list(state.llm_models_used)
    final, used, malformed = None, 0, 0

    for _turn in range(budget + 1):  # at most budget tool turns + 1 final turn (design §2.9)
        prompt = prompts.render("agent.investigate", facts_json=facts_json, tools_json=tools_json,
                                allowed_range=allowed, calls_left=max(budget - used, 0),
                                transcript=json.dumps(transcript, indent=1) if transcript else "")
        try:
            reply = ctx.ask(NODE, prompt)
        except LLMUnavailable as exc:
            errors.append(f"investigate: LLM unavailable ({exc}); continuing without it")
            break
        if ctx.llm.calls:
            models.append(ctx.llm.calls[-1].model)
        obj = parse_json_object(reply)
        if obj and isinstance(obj.get("final"), dict):
            final = obj["final"]
            break
        if obj and isinstance(obj.get("tool"), str):
            used += 1
            call = {"tool": obj["tool"], "args": obj.get("args") or {}}
            try:
                res = reg.call(NODE, obj["tool"], call["args"], requested_by="llm")
                transcript.append({"call": call, "result": res.output.model_dump(mode="json")})
            except ToolError as err:
                transcript.append({"call": call, "error": err.as_payload()})
            continue
        malformed += 1
        transcript.append({"error": "reply was neither a tool call nor a final answer"})
        if malformed >= MAX_MALFORMED:
            errors.append("investigate: two malformed replies; continuing without observations")
            break

    new_records = reg.records[first:]
    ok_calls = {r.id for r in new_records if r.status in ("ok", "no_data")}
    observations, questions = [], []
    for o in (final or {}).get("observations", []) or []:
        if not isinstance(o, dict) or not isinstance(o.get("text"), str):
            continue
        cites = [c for c in o.get("cites", []) if c in ids]
        calls = [c for c in o.get("tool_call_ids", []) if c in ok_calls]
        if cites:  # observations must be grounded in existing items
            observations.append(CrossDomainObservation(text=o["text"], cites=cites,
                                                       tool_call_ids=calls))
    for q in (final or {}).get("questions", []) or []:
        if (isinstance(q, dict) and isinstance(q.get("question"), str)
                and q["question"].strip().endswith("?")):
            related = [r for r in q.get("related_ids", []) if r in ids]
            if related:
                questions.append(Question(question=q["question"].strip(), related_ids=related))
    return {"observations": observations, "candidate_questions": questions[:ctx.max_questions],
            "tool_calls": [*state.tool_calls, *new_records],
            "llm_models_used": [m for m in models if m], "errors": errors}
