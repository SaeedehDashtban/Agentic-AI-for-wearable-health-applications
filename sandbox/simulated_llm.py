"""A deterministic stand-in for an LLM so tutorials and tests run offline.

IMPORTANT: results produced with this simulator illustrate *mechanisms*; they are not evidence
about how a real model behaves. Its behaviour is fully specified here:

- It follows the output format and definitions perfectly.
- Simulated limitation: on long raw input it only "attends to" the first ``VISIBLE_ROWS`` CSV
  rows (two days of 5-minute data). This stands in for the well-known weakness of computing
  statistics over thousands of raw numbers in one pass. Structured facts are read completely.
- Self-critique re-reads the same source with the same limitation, so it shares the blind spot.
- Revision applies the ``[fix: old -> new]`` hints it is given, nothing else.

Prompts use a first line ``TASK: <name>`` and XML-style blocks, which real models also handle.
"""

from __future__ import annotations

import json
import re

from agent.guardrails.number_check import apply_fixes, check_summary_numbers
from agent.prompts.hr_summary import render_summary
from agent.tools.hr_stats import build_facts
from sandbox.synthetic_hr import from_csv

VISIBLE_ROWS = 2 * 288  # two days of 5-minute samples


def _block(prompt: str, tag: str) -> str | None:
    m = re.search(rf"<{tag}>\n?(.*?)\n?</{tag}>", prompt, re.DOTALL)
    return m.group(1) if m else None


def _task(prompt: str) -> str:
    m = re.match(r"TASK:\s*(\w+)", prompt)
    if not m:
        raise ValueError("simulated LLM expects a first line 'TASK: <name>'")
    return m.group(1)


def _facts_from_source(prompt: str) -> dict:
    """What the simulated model 'understands' from its input."""
    facts_json = _block(prompt, "facts_json")
    if facts_json is not None:
        return json.loads(facts_json)
    csv = _block(prompt, "data_csv")
    if csv is None:
        raise ValueError("prompt has neither <facts_json> nor <data_csv>")
    rows = from_csv(csv)[:VISIBLE_ROWS]  # simulated limited attention over raw data
    return build_facts(rows)


REQUIRED_LABELS = ("Resting HR:", "Average HR:", "Max HR:", "Flags:", "Data quality:", "Note:")


def simulated_llm(prompt: str) -> str:
    task = _task(prompt)
    if task in ("direct_summary", "facts_summary"):
        return render_summary(_facts_from_source(prompt))
    if task == "critique":
        draft = _block(prompt, "draft") or ""
        believed = _facts_from_source(prompt)
        issues = check_summary_numbers(draft, believed)
        missing = [label for label in REQUIRED_LABELS if label not in draft]
        lines = [i.to_feedback() for i in issues]
        lines += [f"- Missing section: {label}" for label in missing]
        return "ISSUES:\n" + "\n".join(lines) if lines else "ISSUES: none"
    if task == "revise":
        draft = _block(prompt, "draft") or ""
        feedback = _block(prompt, "feedback") or ""
        return apply_fixes(draft, feedback)
    raise ValueError(f"simulated LLM does not know task {task!r}")


# ---- agent graph tasks (investigate / write_narrative / revise_narrative) ----------------------
# Same caveat as above: deterministic stand-in so the full agent runs offline. It is NOT a model:
# investigate looks at steps around the first anomaly once, then answers; the narrative is the
# template narrative (so offline reports are well-formed), and revise applies [fix: a -> b] hints.

def _json_block(prompt: str, tag: str):
    import json as _json

    raw = _block(prompt, tag)
    return _json.loads(raw) if raw else None


def simulated_agent_llm(prompt: str) -> str:
    import json as _json

    from agent.report.narrative import fallback_narrative

    task = _task(prompt)
    if task == "investigate":
        facts = _json_block(prompt, "facts_json")
        transcript = _json_block(prompt, "transcript") or []
        anomalies = facts.get("anomalies", [])
        if anomalies and not transcript:
            from datetime import datetime, timedelta

            a = anomalies[0]
            start = datetime.fromisoformat(a["start_utc"])
            end = min(datetime.fromisoformat(a["end_utc"]), start + timedelta(hours=2))
            return _json.dumps({"tool": "get_signal_window", "args": {
                "modality": "steps", "start_utc": start.isoformat(), "end_utc": end.isoformat()}})
        observations = []
        for step in transcript:
            res = step.get("result")
            if res and anomalies:
                observations.append({
                    "text": f"Steps around {anomalies[0]['anomaly_id']}: {res['n']} samples.",
                    "cites": [anomalies[0]["anomaly_id"]],
                    "tool_call_ids": [res["tool_call_id"]]})
        return _json.dumps({"final": {"observations": observations, "questions": []}})
    if task == "write_narrative":
        facts = _json_block(prompt, "facts_json")
        limit = int(re.search(r"At most (\d+) questions", prompt).group(1))
        narrative = fallback_narrative(facts, limit)
        if facts.get("knowledge"):  # P2: keep the extractive, cited background texts
            from agent.report.knowledge import extract_texts

            narrative |= extract_texts(facts)
        return _json.dumps(narrative)
    if task == "revise_narrative":
        draft = _json_block(prompt, "draft_json")
        hints = re.findall(r"\[fix: (\S+) -> (\S+)\]", _block(prompt, "issues") or "")
        text = _json.dumps(draft)
        for old, new in hints:
            text = text.replace(old, new, 1)
        return text
    return simulated_llm(prompt)
