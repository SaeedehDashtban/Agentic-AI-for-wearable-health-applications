"""External feedback: check every number in a summary against the computed facts.

Same idea as checking generated SQL by looking at the query's real results: the critic is code
with access to ground truth, not the LLM re-reading its own draft. Each issue carries a
machine-readable fix hint ``[fix: old -> new]`` that a reviser (LLM or code) can apply.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

NUM = r"\d+(?:\.\d+)?"
FLAG_RE = re.compile(r"^-\s*(HIGH_HR_EPISODE|LOW_HR_EPISODE|DATA_GAP)\s+on\s+(\w+)")


@dataclass(frozen=True)
class Issue:
    line: str
    problem: str
    fixes: tuple[tuple[str, str], ...] = ()  # (old, new) replacements within the line
    remove: bool = False

    def to_feedback(self) -> str:
        hints = " ".join(f"[fix: {old} -> {new}]" for old, new in self.fixes)
        if self.remove:
            hints = "[fix: remove line]"
        return f'- Line "{self.line}": {self.problem} {hints}'.rstrip()


def _close(a: float, b: float | None, tol: float) -> bool:
    return b is not None and abs(a - b) <= tol


def _flatten_numbers(obj) -> list[float]:
    if isinstance(obj, bool):
        return []
    if isinstance(obj, int | float):
        return [float(obj)]
    if isinstance(obj, dict):
        return [n for v in obj.values() for n in _flatten_numbers(v)]
    if isinstance(obj, list):
        return [n for v in obj for n in _flatten_numbers(v)]
    return []


def _fmt(n: float) -> str:
    return str(int(n)) if float(n).is_integer() else str(n)


def _check_labelled(line: str, label: str, expected, tol: float) -> Issue | None:
    m = re.match(rf"^{label}:\s*({NUM})", line)
    if not m:
        return None
    value = float(m.group(1))
    if _close(value, expected, tol):
        return None
    return Issue(line, f"{label} {m.group(1)} does not match the data ({expected}).",
                 ((m.group(1), _fmt(expected)),))


def _check_flag(line: str, kind: str, day: str, facts: dict, tol: float) -> Issue | None:
    matches = [f for f in facts.get("flags", []) if f["type"] == kind and f["day"] == day]
    if not matches:
        return Issue(line, f"no {kind} on {day} in the data.", remove=True)
    flag = matches[0]
    fixes: list[tuple[str, str]] = []
    problems: list[str] = []
    if kind == "DATA_GAP":
        m = re.search(rf"({NUM})%", line)
        if m and not _close(float(m.group(1)), flag["coverage_pct"], tol):
            fixes.append((m.group(1), _fmt(flag["coverage_pct"])))
            problems.append(f"coverage is {flag['coverage_pct']}%")
    else:
        t = re.search(r"at (\d{1,2}:\d{2})", line)
        if t and t.group(1) != flag["start"]:
            fixes.append((t.group(1), flag["start"]))
            problems.append(f"episode starts at {flag['start']}")
        d = re.search(rf"({NUM}) min", line)
        if d and not _close(float(d.group(1)), flag["duration_min"], tol):
            fixes.append((d.group(1), _fmt(flag["duration_min"])))
            problems.append(f"duration is {flag['duration_min']} min")
        key, word = ("peak_bpm", "peak") if kind == "HIGH_HR_EPISODE" else ("lowest_bpm", "lowest")
        p = re.search(rf"{word} ({NUM})", line)
        if p and not _close(float(p.group(1)), flag[key], tol):
            fixes.append((p.group(1), _fmt(flag[key])))
            problems.append(f"{word} is {flag[key]} bpm")
    if not fixes:
        return None
    return Issue(line, "; ".join(problems) + ".", tuple(fixes))


def check_summary_numbers(summary: str, facts: dict, tol: float = 1.0) -> list[Issue]:
    """Return one Issue per line whose numbers are not supported by ``facts``."""
    issues: list[Issue] = []
    all_numbers = _flatten_numbers(facts)
    for raw in summary.splitlines():
        line = raw.strip()
        if not line:
            continue
        issue: Issue | None = None
        if line.startswith("Resting HR:"):
            issue = _check_labelled(line, "Resting HR", facts.get("resting_hr"), tol)
        elif line.startswith("Average HR:"):
            issue = _check_labelled(line, "Average HR", facts.get("average_hr"), tol)
        elif line.startswith("Max HR:"):
            m = re.match(rf"^Max HR:\s*({NUM})\s*bpm(?:\s*\((\w+)\))?", line)
            if m:
                fixes = []
                if not _close(float(m.group(1)), facts.get("max_hr"), tol):
                    fixes.append((m.group(1), _fmt(facts["max_hr"])))
                if m.group(2) and m.group(2) != facts.get("max_hr_day"):
                    fixes.append((m.group(2), facts["max_hr_day"]))
                if fixes:
                    issue = Issue(line, f"the data max is {facts['max_hr']} bpm "
                                        f"on {facts['max_hr_day']}.", tuple(fixes))
        elif (fm := FLAG_RE.match(line)):
            issue = _check_flag(line, fm.group(1), fm.group(2), facts, tol)
        elif line.startswith("Data quality:"):
            m = re.search(rf"({NUM})/({NUM}) days", line)
            if m:
                fixes = []
                if not _close(float(m.group(1)), facts.get("days_with_good_coverage"), 0):
                    fixes.append((m.group(1), _fmt(facts["days_with_good_coverage"])))
                if not _close(float(m.group(2)), facts.get("days"), 0):
                    fixes.append((m.group(2), _fmt(facts["days"])))
                if fixes:
                    issue = Issue(line, f"{facts['days_with_good_coverage']} of {facts['days']} "
                                        f"days have good coverage.", tuple(fixes))
        else:
            # Generic rule: any other number must match some value in the facts.
            cleaned = re.sub(r"\d{4}-\d{2}-\d{2}|\d{1,2}:\d{2}", " ", line)
            bad = [n for n in re.findall(NUM, cleaned)
                   if not any(_close(float(n), v, tol) for v in all_numbers)]
            if bad:
                issue = Issue(line, f"number(s) {', '.join(bad)} not found in the data.")
        if issue:
            issues.append(issue)
    return issues


def format_feedback(issues: list[Issue]) -> str:
    if not issues:
        return "No issues: every number matches the data."
    return "\n".join(issue.to_feedback() for issue in issues)


def apply_fixes(summary: str, feedback: str) -> str:
    """Apply ``[fix: old -> new]`` / ``[fix: remove line]`` hints to the quoted lines."""
    fixes: dict[str, list[tuple[str, str]]] = {}
    removals: set[str] = set()
    for fb in feedback.splitlines():
        m = re.match(r'^- Line "(.*)":', fb)
        if not m:
            continue
        target = m.group(1)
        if "[fix: remove line]" in fb:
            removals.add(target)
        for old, new in re.findall(r"\[fix: (\S+) -> (\S+)\]", fb):
            fixes.setdefault(target, []).append((old, new))
    out = []
    for raw in summary.splitlines():
        line = raw.strip()
        if line in removals:
            continue
        for old, new in fixes.get(line, []):
            line = re.sub(rf"(?<![\d.]){re.escape(old)}(?![\d.])", new, line, count=1)
        out.append(line)
    if "Flags:" in out:  # keep the format valid if every flag line was removed
        i = out.index("Flags:")
        if i + 1 >= len(out) or not out[i + 1].startswith("-"):
            out.insert(i + 1, "- none")
    return "\n".join(out)
