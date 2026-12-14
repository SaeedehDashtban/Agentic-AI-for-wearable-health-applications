"""Shared output contract for the weekly heart-rate summary.

A fixed format keeps direct generation and the workflow comparable, and lets the eval and the
number checker parse summaries deterministically.
"""

from __future__ import annotations

from agent.prompts.library import text

# The disclaimer is data checked by code (eval, guardrails), so it stays a constant here.
DISCLAIMER = "Synthetic data. Draft for clinician review; not a diagnosis."

# Prompt fragments live in versioned templates (src/agent/prompts/templates/); these names are
# kept so existing imports keep working.
DEFINITIONS = text("tutorial.definitions", version=1)
SUMMARY_FORMAT = text("tutorial.summary_format", version=1, disclaimer=DISCLAIMER)


def render_summary(facts: dict) -> str:
    """Deterministic rendering of a fact sheet in SUMMARY_FORMAT (used by the simulated LLM)."""
    lines = [
        f"Resting HR: {facts['resting_hr']} bpm",
        f"Average HR: {facts['average_hr']} bpm",
        f"Max HR: {facts['max_hr']} bpm ({facts['max_hr_day']})",
        "Flags:",
    ]
    for f in facts["flags"] or []:
        if f["type"] == "HIGH_HR_EPISODE":
            lines.append(f"- HIGH_HR_EPISODE on {f['day']} at {f['start']}: "
                         f"{f['duration_min']} min, peak {f['peak_bpm']} bpm")
        elif f["type"] == "LOW_HR_EPISODE":
            lines.append(f"- LOW_HR_EPISODE on {f['day']} at {f['start']}: "
                         f"{f['duration_min']} min, lowest {f['lowest_bpm']} bpm")
        else:
            lines.append(f"- DATA_GAP on {f['day']}: {f['coverage_pct']}% coverage")
    if not facts["flags"]:
        lines.append("- none")
    lines.append(f"Data quality: {facts['days_with_good_coverage']}/{facts['days']} days "
                 f"with at least {facts['coverage_threshold_pct']}% coverage")
    lines.append(f"Note: {DISCLAIMER}")
    return "\n".join(lines)
