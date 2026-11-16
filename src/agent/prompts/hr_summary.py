"""Shared output contract for the weekly heart-rate summary.

A fixed format keeps direct generation and the workflow comparable, and lets the eval and the
number checker parse summaries deterministically.
"""

from __future__ import annotations

DISCLAIMER = "Synthetic data. Draft for clinician review; not a diagnosis."

DEFINITIONS = """Definitions:
- Resting HR = mean of all readings between 00:00 and 06:00 over the week.
- HIGH_HR_EPISODE = at least 30 consecutive minutes with HR >= 130 bpm.
- LOW_HR_EPISODE = at least 30 consecutive minutes with HR < 40 bpm.
- DATA_GAP = a day where fewer than 80% of the expected 5-minute readings are present."""

SUMMARY_FORMAT = f"""Answer in exactly this format (no other text):
Resting HR: <n> bpm
Average HR: <n> bpm
Max HR: <n> bpm (<Mon|Tue|Wed|Thu|Fri|Sat|Sun>)
Flags:
- HIGH_HR_EPISODE on <Day> at <HH:MM>: <minutes> min, peak <n> bpm
- LOW_HR_EPISODE on <Day> at <HH:MM>: <minutes> min, lowest <n> bpm
- DATA_GAP on <Day>: <pct>% coverage
(one line per flag; write "- none" if there are no flags)
Data quality: <k>/<days> days with at least 80% coverage
Note: {DISCLAIMER}"""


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
