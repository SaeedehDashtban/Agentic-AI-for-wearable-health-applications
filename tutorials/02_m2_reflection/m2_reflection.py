"""Module 2: generate -> critique -> revise.

1. self_reflection: the same LLM critiques its own draft, seeing the same input it had.
2. external_feedback_reflection: code checks every number in the draft against facts computed
   from the data (like checking generated SQL against the real query results), and the LLM
   revises using that feedback. Loops until the checker is satisfied or max_rounds is reached.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "01_m1_agentic_workflows"))

from agent.guardrails.number_check import check_summary_numbers, format_feedback  # noqa: E402
from agent.llm import LLMClient  # noqa: E402
from agent.prompts.hr_summary import DEFINITIONS, SUMMARY_FORMAT  # noqa: E402
from agent.tools.hr_stats import build_facts  # noqa: E402
from m1_workflows import SYSTEM, RunResult, decomposed_workflow, direct_generation  # noqa: E402
from sandbox.synthetic_hr import to_csv  # noqa: E402


def critique_prompt(draft: str, source_block: str) -> str:
    return (
        "TASK: critique\n"
        "Review the draft weekly heart-rate summary against the source. Check every number, "
        "every flag, and the required format. List each problem on its own line as\n"
        '- Line "<exact line>": <problem> [fix: <old> -> <new>]\n'
        'or answer exactly "ISSUES: none".\n'
        f"{DEFINITIONS}\n{SUMMARY_FORMAT}\n"
        f"<draft>\n{draft}\n</draft>\n{source_block}"
    )


def revise_prompt(draft: str, feedback: str) -> str:
    return (
        "TASK: revise\n"
        "Revise the draft using the feedback. Change only what the feedback identifies; keep "
        "the exact output format.\n"
        f"{SUMMARY_FORMAT}\n"
        f"<draft>\n{draft}\n</draft>\n<feedback>\n{feedback}\n</feedback>"
    )


def self_reflection(draft: str, source_block: str, llm: LLMClient) -> RunResult:
    """Critic = the same model, with the same input the generator had (no new information)."""
    critique = llm.complete(critique_prompt(draft, source_block), system=SYSTEM)
    trace = [{"step": "llm_self_critique", "output": critique}]
    if critique.strip() == "ISSUES: none":
        return RunResult(draft, trace)
    revised = llm.complete(revise_prompt(draft, critique), system=SYSTEM)
    trace.append({"step": "llm_revise"})
    return RunResult(revised, trace)


def external_feedback_reflection(draft: str, facts: dict, llm: LLMClient,
                                 max_rounds: int = 2) -> RunResult:
    """Critic = code with ground truth. Costs no LLM call when the draft is already correct."""
    trace: list[dict] = []
    for round_no in range(1, max_rounds + 1):
        issues = check_summary_numbers(draft, facts)
        trace.append({"step": "number_check", "round": round_no, "issues": len(issues)})
        if not issues:
            break
        draft = llm.complete(revise_prompt(draft, format_feedback(issues)), system=SYSTEM)
        trace.append({"step": "llm_revise", "round": round_no})
    return RunResult(draft, trace)


# ---- Pipelines used by the eval -------------------------------------------------------------

def csv_block(rows: list[dict]) -> str:
    return f"<data_csv>\n{to_csv(rows)}\n</data_csv>"


def facts_block(facts: dict) -> str:
    return f"<facts_json>\n{json.dumps(facts, indent=2)}\n</facts_json>"


def direct_then_self(rows, llm) -> str:
    draft = direct_generation(rows, llm).summary
    return self_reflection(draft, csv_block(rows), llm).summary


def direct_then_external(rows, llm) -> str:
    draft = direct_generation(rows, llm).summary
    return external_feedback_reflection(draft, build_facts(rows), llm).summary


def workflow_then_self(rows, llm) -> str:
    draft = decomposed_workflow(rows, llm).summary
    return self_reflection(draft, facts_block(build_facts(rows)), llm).summary


def workflow_then_external(rows, llm) -> str:
    draft = decomposed_workflow(rows, llm).summary
    return external_feedback_reflection(draft, build_facts(rows), llm).summary
