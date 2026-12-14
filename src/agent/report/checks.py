"""guardrail_check (design §2.8, M2 reflection with EXTERNAL feedback). Deterministic.

Narrative fields (summary, finding texts, questions) are checked against the report's own
structured facts, which all come from code:
- numbers: every number must equal a fact at the precision written ("140" ok for 139.8, "141" not);
- times (HH:MM) must be times of report items; dates must be in the window; a weekday next to a
  date must be that date's weekday; a weekday in a sentence with an item's time must be that
  item's day (fixes critical-review finding F6: wrong times/weekdays used to pass);
- omission: every anomaly of severity review+ and every DATA_GAP is mentioned in the summary;
- forbidden terms (diagnosis/treatment language, agent.toml [guardrails]);
- questions: end with "?", no imperative advice, at most N, related ids exist;
- citations: every referenced id exists.
Structural checks (schema, disclaimer, attention level = rules, structural refs) catch code bugs.
Each issue says whether the writer can fix it ("narrative") or the run must fail ("structural").
"""

from __future__ import annotations

import re
from datetime import date, datetime

import jsonschema

from agent import config
from agent.report.assemble import DISCLAIMER, report_schema
from agent.report.text import MONTHS, WEEKDAYS, parse_iso
from agent.state import GuardrailIssue

NARRATIVE = "narrative"
STRUCTURAL = "structural"
TIME_RE = re.compile(r"\b([01]?\d|2[0-4]):([0-5]\d)\b")
ISO_DATE_RE = re.compile(r"\b(\d{4})-(\d{2})-(\d{2})(?:T[\d:]+Z?)?\b")
MONTH_ALT = "|".join(m[:3] + f"(?:{m[3:]})?" for m in MONTHS)
DAY_ALT = "|".join(d[:3] + f"(?:{d[3:]})?" for d in WEEKDAYS)
DATE_WORDS_RE = re.compile(rf"\b(\d{{1,2}})\s+({MONTH_ALT})\b\.?(?:\s+(\d{{4}}))?", re.I)
WEEKDAY_DATE_RE = re.compile(rf"\b({DAY_ALT})\b,?\s+(\d{{1,2}})\s+({MONTH_ALT})\b", re.I)
WEEKDAY_RE = re.compile(rf"\b({DAY_ALT})\b", re.I)
NUM_RE = re.compile(r"(?<![\w.:/-])(\d+(?:\.\d+)?)(?![\w:/]|\.\d)")
ID_RE = re.compile(r"\b(A\d+|DQ\d+|N\d+|tc-\d+)\b")
TYPE_WORDS = {
    "HIGH_HR_AT_REST": ("heart rate",), "LOW_HR_EPISODE": ("heart rate",),
    "ELEVATED_RESTING_HR": ("resting heart rate",), "POOR_SLEEP_STREAK": ("sleep",),
    "MISSED_MEDICATION": ("dose", "medication"), "STRESS_EPISODE": ("eda", "stress"),
    "LOW_ACTIVITY_DAY": ("step", "activity"),
}
GAP_WORDS = ("no ", "gap", "missing", "not worn", "removed", "without data")


def _weekday_index(word: str) -> int:
    return next(i for i, d in enumerate(WEEKDAYS) if d.lower().startswith(word.lower()[:3]))


def _month_index(word: str) -> int:
    return next(i for i, m in enumerate(MONTHS) if m.lower().startswith(word.lower()[:3])) + 1


class Facts:
    """Everything the narrative is allowed to state, collected from non-narrative fields."""

    def __init__(self, report: dict, notable=()):
        self.numbers: set[float] = set()
        self.times: set[str] = set()
        self.dates: set[date] = set()
        self.year = int(report["period"]["start_utc"][:4])
        period = report["period"]
        start, end = parse_iso(period["start_utc"]), parse_iso(period["end_utc"])
        d = start.date()
        while datetime.combine(d, start.time(), start.tzinfo) < end:
            self.dates.add(d)
            d = date.fromordinal(d.toordinal() + 1)
        self.dates.add(date.fromordinal(start.date().toordinal() - 1))  # night before the week
        self.items: list[tuple[datetime, datetime, str]] = []  # (start, end, id)
        for a in report["anomalies"]:
            self.items.append((parse_iso(a["start_utc"]), parse_iso(a["end_utc"]),
                               a["anomaly_id"]))
        for i in report["data_quality"]:
            self.items.append((parse_iso(i["start_utc"]), parse_iso(i["end_utc"]), i["issue_id"]))
        self.ids = {x[2] for x in self.items} | {t["id"] for t in
                                                 report["provenance"]["tool_calls"]}
        skip = {"summary", "text", "question", "knowledge"}  # P2 section: checked separately
        self._walk(report, skip)
        # Notable (non-flagged) events are produced by code but have no structured slot in the
        # report schema; their times/numbers are facts too.
        for n in notable:
            self.items.append((n.start_utc, n.end_utc, n.event_id))
            self.ids.add(n.event_id)
            self.times |= {n.start_utc.strftime("%H:%M"), n.end_utc.strftime("%H:%M")}
            self._walk([e.model_dump() for e in n.evidence], set())
            self._from_text(n.why_not_flagged)

    def _walk(self, node, skip):
        if isinstance(node, dict):
            for k, v in node.items():
                if k not in skip:
                    self._walk(v, skip)
        elif isinstance(node, list):
            for v in node:
                self._walk(v, skip)
        elif isinstance(node, bool) or node is None:
            return
        elif isinstance(node, int | float):
            self.numbers.add(float(node))
        elif isinstance(node, str):
            self._from_text(node)

    def _from_text(self, s: str):
        for m in ISO_DATE_RE.finditer(s):
            t = re.search(r"T(\d{2}):(\d{2})", m.group(0))
            if t:
                self.times.add(f"{t.group(1)}:{t.group(2)}")
        s = ISO_DATE_RE.sub(" ", s)
        for m in TIME_RE.finditer(s):
            self.times.add(f"{int(m.group(1)):02d}:{m.group(2)}")
        s = TIME_RE.sub(" ", s)
        s = DATE_WORDS_RE.sub(" ", s)
        for m in NUM_RE.finditer(ID_RE.sub(" ", s)):
            self.numbers.add(float(m.group(1)))

    def matches(self, written: str) -> bool:
        decimals = len(written.split(".")[1]) if "." in written else 0
        value = float(written)
        return any(round(f, decimals) == value for f in self.numbers)

    def nearest(self, written: str) -> float | None:
        value = float(written)
        return min(self.numbers, key=lambda f: abs(f - value), default=None)


def _issue(check, kind, location, message, fix_hint=None) -> GuardrailIssue:
    return GuardrailIssue(check=check, kind=kind, location=location, message=message,
                          fix_hint=fix_hint)


def check_text(text: str, location: str, facts: Facts) -> list[GuardrailIssue]:
    """Numbers, times, dates, weekdays and forbidden terms in one narrative text."""
    issues = []
    for pattern in config.FORBIDDEN_PATTERNS:
        m = re.search(pattern, text, re.I)
        if m:
            issues.append(_issue("forbidden_terms", NARRATIVE, location,
                                 f"diagnosis/treatment language: {m.group(0)!r}",
                                 "rephrase as a neutral observation; no diagnosis or advice"))
    for sentence in re.split(r"(?<=[.!?])\s+", text):
        # weekday next to a date must agree
        for m in WEEKDAY_DATE_RE.finditer(sentence):
            try:
                d = date(facts.year, _month_index(m.group(3)), int(m.group(2)))
            except ValueError:
                continue
            if d.weekday() != _weekday_index(m.group(1)):
                issues.append(_issue("numbers", NARRATIVE, location,
                                     f"{m.group(0)!r}: {d.isoformat()} is a "
                                     f"{WEEKDAYS[d.weekday()]}",
                                     f"[fix: {m.group(1)} -> {WEEKDAYS[d.weekday()][:3]}]"))
        # dates must be in the window
        for m in DATE_WORDS_RE.finditer(sentence):
            try:
                d = date(int(m.group(3) or facts.year), _month_index(m.group(2)), int(m.group(1)))
            except ValueError:
                d = None
            if d is None or d not in facts.dates:
                issues.append(_issue("numbers", NARRATIVE, location,
                                     f"date {m.group(0)!r} is outside the report week"))
        # times must be times of report items; weekday with an item time must be its day
        times = [f"{int(h):02d}:{mm}" for h, mm in TIME_RE.findall(sentence)]
        for t in times:
            if t not in facts.times:
                issues.append(_issue("numbers", NARRATIVE, location,
                                     f"time {t} does not match any time in the data",
                                     "use the exact start/end times of the item"))
        item_days = {s.weekday() for s, e, _ in facts.items
                     if s.strftime("%H:%M") in times or e.strftime("%H:%M") in times} | \
                    {e.weekday() for s, e, _ in facts.items if e.strftime("%H:%M") in times}
        if item_days:
            for m in WEEKDAY_RE.finditer(WEEKDAY_DATE_RE.sub(" ", sentence)):
                if _weekday_index(m.group(1)) not in item_days:
                    allowed = "/".join(WEEKDAYS[i] for i in sorted(item_days))
                    issues.append(_issue("numbers", NARRATIVE, location,
                                         f"weekday {m.group(1)!r} does not match the item at "
                                         f"{'/'.join(times)} ({allowed})"))
        # numbers
        cleaned = DATE_WORDS_RE.sub(" ", TIME_RE.sub(" ", ISO_DATE_RE.sub(" ", sentence)))
        for m in NUM_RE.finditer(ID_RE.sub(" ", cleaned)):
            written = m.group(1)
            if not facts.matches(written):
                near = facts.nearest(written)
                hint = f"[fix: {written} -> {near:g}]" if near is not None else None
                issues.append(_issue("numbers", NARRATIVE, location,
                                     f"number {written} is not supported by the data", hint))
    for m in ID_RE.finditer(text):
        if m.group(1) not in facts.ids:
            issues.append(_issue("citations", NARRATIVE, location,
                                 f"{m.group(1)} does not exist in this report"))
    return issues


def _plain(text: str) -> str:
    """Narrative text without [kb:...]/[hist:...] citation ids (no-op for P1 reports)."""
    from agent.report.knowledge import CITE_RE

    return CITE_RE.sub(" ", text)


def run_checks(report: dict, attention_level: str | None, notable=(),
               knowledge=None) -> list[GuardrailIssue]:
    """``knowledge`` (P2): the run's KnowledgeContext, needed to check citations against the
    retrieved passages. P1 reports have no ``knowledge`` section and are checked as before."""
    issues: list[GuardrailIssue] = []
    # ---- structural ----
    for err in jsonschema.Draft202012Validator(report_schema()).iter_errors(report):
        issues.append(_issue("schema", STRUCTURAL, "/".join(map(str, err.path)) or "$",
                             err.message[:200]))
    if report.get("disclaimer") != DISCLAIMER:
        issues.append(_issue("disclaimer", STRUCTURAL, "disclaimer", "disclaimer text changed"))
    if issues:
        return issues  # nothing below is meaningful on a malformed report
    if report["overview"]["attention_level"] != (attention_level or "routine"):
        issues.append(_issue("attention_level", STRUCTURAL, "overview.attention_level",
                             "attention level differs from the rule outcome"))
    facts = Facts(report, notable)
    tool_ids = {t["id"] for t in report["provenance"]["tool_calls"]}
    struct_refs = [m["evidence_ref"] for m in report["overview"]["key_metrics"]]
    for d in report["domains"]:
        struct_refs += [m["evidence_ref"] for m in d["metrics"]]
        for f in d["findings"]:
            struct_refs += f["evidence_refs"]
    for a in report["anomalies"]:
        struct_refs += [e["tool_call_id"] for e in a["evidence"]]
    for ref in struct_refs:
        if ref and ref not in tool_ids:
            issues.append(_issue("citations", STRUCTURAL, "evidence", f"{ref} is not a tool call"))

    # ---- narrative ----
    summary = report["overview"]["summary"]
    issues += check_text(_plain(summary), "overview.summary", facts)
    for d in report["domains"]:
        for k, f in enumerate(d["findings"]):
            issues += check_text(_plain(f["text"]), f"domains.{d['domain']}.findings[{k}].text",
                                 facts)
    qs = report["questions_for_clinician"]
    if len(qs) > config.MAX_QUESTIONS:
        issues.append(_issue("questions", NARRATIVE, "questions",
                             f"{len(qs)} questions; at most {config.MAX_QUESTIONS}"))
    for k, q in enumerate(qs):
        loc, text = f"questions[{k}]", q["question"].strip()
        if not text.endswith("?"):
            issues.append(_issue("questions", NARRATIVE, loc, "must be a question ending in '?'"))
        first = text.split(" ", 1)[0].lower().strip(",")
        if first in config.IMPERATIVE_STARTS:
            issues.append(_issue("questions", NARRATIVE, loc,
                                 f"starts with advice ({first!r}); ask, don't instruct"))
        bad = [r for r in q["related_ids"] if r not in facts.ids]
        if bad:
            issues.append(_issue("citations", NARRATIVE, loc, f"unknown related ids {bad}"))
        issues += check_text(_plain(text), loc, facts)
    low = summary.lower()
    for a in report["anomalies"]:
        if a["severity"] == "info":
            continue
        day = WEEKDAYS[parse_iso(a["start_utc"]).weekday()]
        words = TYPE_WORDS.get(a["type"], ())
        if not any(w in low for w in words) or day[:3].lower() not in low:
            issues.append(_issue("omission", NARRATIVE, "overview.summary",
                                 f"summary must mention {a['anomaly_id']} ({a['type']}, "
                                 f"{day})", f"mention {words[0]} on {day}"))
    for i in report["data_quality"]:
        if i["type"] == "DATA_GAP":
            day = WEEKDAYS[parse_iso(i["start_utc"]).weekday()]
            if day[:3].lower() not in low or not any(w in low for w in GAP_WORDS):
                issues.append(_issue("omission", NARRATIVE, "overview.summary",
                                     f"summary must mention data gap {i['issue_id']} ({day})"))
    if report.get("knowledge"):
        from agent.report.knowledge import check_knowledge

        issues += check_knowledge(report, knowledge, facts, check_text)
    return issues
