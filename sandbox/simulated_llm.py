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
