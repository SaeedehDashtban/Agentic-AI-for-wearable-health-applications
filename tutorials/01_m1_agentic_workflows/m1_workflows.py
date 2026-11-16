"""Module 1: the same task done two ways.

Task: summarize one week of a synthetic patient's heart-rate data for a clinician.

(a) direct_generation: one prompt with all raw data -> one LLM answer.
(b) decomposed_workflow: four fixed steps; code does the numbers, the LLM only writes.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field

from agent.llm import LLMClient
from agent.prompts.hr_summary import DEFINITIONS, SUMMARY_FORMAT
from agent.tools.hr_stats import WEEKDAYS, compute_stats, data_quality, detect_episodes
from sandbox.synthetic_hr import to_csv

SYSTEM = ("You summarize synthetic wearable data for a clinician. You support clinicians; "
          "you never diagnose or prescribe.")


@dataclass
class RunResult:
    summary: str
    trace: list[dict] = field(default_factory=list)  # audit trail of steps (requirement R6)


def direct_prompt(rows: list[dict]) -> str:
    return (
        "TASK: direct_summary\n"
        "Summarize this patient's week of heart-rate data (5-minute samples, empty = missing).\n"
        f"{DEFINITIONS}\n{SUMMARY_FORMAT}\n"
        f"<data_csv>\n{to_csv(rows)}\n</data_csv>"
    )


def direct_generation(rows: list[dict], llm: LLMClient) -> RunResult:
    """(a) Non-agentic baseline: a single LLM call over the raw data."""
    summary = llm.complete(direct_prompt(rows), system=SYSTEM)
    return RunResult(summary, [{"step": "llm_direct_summary", "rows_in_prompt": len(rows)}])


def facts_prompt(facts: dict) -> str:
    return (
        "TASK: facts_summary\n"
        "Write the weekly heart-rate summary using ONLY the facts below. Copy numbers exactly; "
        "do not compute or invent any number.\n"
        f"{DEFINITIONS}\n{SUMMARY_FORMAT}\n"
        f"<facts_json>\n{json.dumps(facts, indent=2)}\n</facts_json>"
    )


def decomposed_workflow(rows: list[dict], llm: LLMClient) -> RunResult:
    """(b) Agentic workflow with fixed steps chosen by the developer."""
    trace: list[dict] = []

    quality = data_quality(rows)  # step 1: validate data (code)
    trace.append({"step": "data_quality", "output": quality})

    stats = compute_stats(rows)  # step 2: statistics (code tool)
    trace.append({"step": "compute_stats", "output": stats})

    flags = detect_episodes(rows)  # step 3: flag episodes and gaps (code tool)
    for day, pct in quality["coverage_pct"].items():
        if pct < quality["coverage_threshold_pct"]:
            flags.append({"type": "DATA_GAP", "day": day, "coverage_pct": pct})
    trace.append({"step": "detect_flags", "output": flags})

    flags.sort(key=lambda f: (WEEKDAYS.index(f["day"]), f.get("start", "")))
    facts = {**stats, **quality, "flags": flags}
    summary = llm.complete(facts_prompt(facts), system=SYSTEM)  # step 4: write (LLM)
    trace.append({"step": "llm_write_summary"})
    return RunResult(summary, trace)
