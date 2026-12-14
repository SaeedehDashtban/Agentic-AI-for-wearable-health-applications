"""Long-term memory: the system of record for reviewed weeks (ADR 0013 + amendment).

- Only weeks a reviewer **accepted** (or accepted with edits) are stored; ``record_week`` refuses
  anything else, so a rejected report can never become history.
- Stored: weekly key metrics, anomalies (type, rule, severity, window, code-generated description
  and evidence statements) and data-quality issues, all copied from the final report's structured
  fields. Not stored for the LLM: the narrative summary. Reviewer comments are kept for display
  only and are never indexed or sent to an LLM.
- Every read is for ONE patient (``patient_id`` is a required argument); there is no query
  across patients.
- ``review_source`` records whether a clinician or the simulated bootstrap review accepted the week.
- Retention: weeks older than ``retention_weeks`` before the newest stored week are deleted.
The derived search index (``knowledge.history``, collection ``patient_history__<id>``) can always
be rebuilt from this store.
"""

from __future__ import annotations

import hashlib
import json
import re
import sqlite3
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Literal

PATIENT_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9-]{1,62}[A-Za-z0-9]$")
ACCEPTED = ("accepted", "accepted_with_edits")
ReviewSource = Literal["clinician", "simulated"]


class MemoryRuleError(RuntimeError):
    """Raised for writes the memory rules do not allow."""


def check_patient_id(patient_id: str) -> str:
    if not isinstance(patient_id, str) or not PATIENT_ID_RE.match(patient_id):
        raise MemoryRuleError(f"invalid patient id {patient_id!r}")
    return patient_id


def iso_week(start_utc: str | datetime) -> str:
    d = datetime.fromisoformat(str(start_utc).replace("Z", "+00:00")) if isinstance(
        start_utc, str) else start_utc
    y, w, _ = d.isocalendar()
    return f"{y}-W{w:02d}"


def week_monday(week: str) -> date:
    y, w = week.split("-W")
    return date.fromisocalendar(int(y), int(w), 1)


@dataclass(frozen=True)
class WeekRecord:
    patient_id: str
    week: str                      # ISO week, e.g. 2026-W09
    week_start_utc: str
    run_id: str
    report_id: str
    report_sha256: str
    attention_level: str
    decision: str
    review_source: str
    reviewed_by: str
    reviewed_at_utc: str
    metrics: list[dict]
    anomalies: list[dict]
    data_quality: list[dict]
    comments: str | None           # display only; never indexed, never sent to an LLM


SCHEMA = """
CREATE TABLE IF NOT EXISTS weeks (
    patient_id TEXT NOT NULL,
    week TEXT NOT NULL,
    week_start_utc TEXT NOT NULL,
    run_id TEXT NOT NULL,
    report_id TEXT NOT NULL,
    report_sha256 TEXT NOT NULL,
    attention_level TEXT NOT NULL,
    decision TEXT NOT NULL CHECK (decision IN ('accepted', 'accepted_with_edits')),
    review_source TEXT NOT NULL CHECK (review_source IN ('clinician', 'simulated')),
    reviewed_by TEXT NOT NULL,
    reviewed_at_utc TEXT NOT NULL,
    metrics_json TEXT NOT NULL,
    anomalies_json TEXT NOT NULL,
    data_quality_json TEXT NOT NULL,
    comments TEXT,
    stored_at_utc TEXT NOT NULL,
    PRIMARY KEY (patient_id, week)
)"""


def _anomaly(a: dict) -> dict:
    return {k: a.get(k) for k in ("anomaly_id", "type", "severity", "rule_id", "start_utc",
                                  "end_utc", "description", "confidence")} | {
        "evidence": [e["statement"] for e in a.get("evidence", [])],
        "caveat": a.get("data_quality_caveat")}


def _dq(i: dict) -> dict:
    return {k: i.get(k) for k in ("issue_id", "type", "device", "modalities", "start_utc",
                                  "end_utc", "coverage_pct", "impact")}


def week_from_report(report: dict, review_source: ReviewSource) -> WeekRecord:
    """The memory record of a FINAL report (structured fields only; no narrative)."""
    review = report.get("review") or {}
    decision = review.get("decision")
    if decision not in ACCEPTED:
        raise MemoryRuleError(f"only accepted weeks are stored (decision: {decision!r})")
    if review_source not in ("clinician", "simulated"):
        raise MemoryRuleError(f"unknown review_source {review_source!r}")
    canonical = json.dumps(report, sort_keys=True, default=str)
    return WeekRecord(
        patient_id=check_patient_id(report["patient"]["patient_id"]),
        week=iso_week(report["period"]["start_utc"]),
        week_start_utc=report["period"]["start_utc"],
        run_id=report["provenance"]["run_id"],
        report_id=report["report_id"],
        report_sha256=hashlib.sha256(canonical.encode()).hexdigest(),
        attention_level=report["overview"]["attention_level"],
        decision=decision, review_source=review_source,
        reviewed_by=review["reviewed_by"], reviewed_at_utc=review["reviewed_at_utc"],
        metrics=[{k: m.get(k) for k in ("name", "value", "unit", "scope")}
                 for m in report["overview"].get("key_metrics", [])],
        anomalies=[_anomaly(a) for a in report.get("anomalies", [])],
        data_quality=[_dq(i) for i in report.get("data_quality", [])],
        comments=review.get("comments"),
    )


class MemoryStore:
    def __init__(self, path: Path, retention_weeks: int = 12):
        path.parent.mkdir(parents=True, exist_ok=True)
        self.path, self.retention_weeks = path, retention_weeks
        self._db = sqlite3.connect(path)
        self._db.execute(SCHEMA)

    def close(self) -> None:
        self._db.close()

    def record_week(self, week: WeekRecord) -> list[str]:
        """Insert or replace one accepted week; returns the weeks removed by retention."""
        if week.decision not in ACCEPTED:
            raise MemoryRuleError("only accepted weeks are stored")
        with self._db:
            self._db.execute(
                "INSERT OR REPLACE INTO weeks VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (week.patient_id, week.week, week.week_start_utc, week.run_id, week.report_id,
                 week.report_sha256, week.attention_level, week.decision, week.review_source,
                 week.reviewed_by, week.reviewed_at_utc, json.dumps(week.metrics),
                 json.dumps(week.anomalies), json.dumps(week.data_quality), week.comments,
                 datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")))
        return self.apply_retention(week.patient_id)

    def weeks(self, patient_id: str, before_week: str | None = None,
              n: int | None = None) -> list[WeekRecord]:
        """This patient's stored weeks, newest first (optionally only before ``before_week``)."""
        check_patient_id(patient_id)
        sql, args = "SELECT * FROM weeks WHERE patient_id = ?", [patient_id]
        if before_week:
            sql += " AND week < ?"
            args.append(before_week)
        sql += " ORDER BY week DESC"
        if n is not None:
            sql += " LIMIT ?"
            args.append(int(n))
        return [self._row(r) for r in self._db.execute(sql, args).fetchall()]

    def apply_retention(self, patient_id: str) -> list[str]:
        rows = self.weeks(patient_id)
        if not rows:
            return []
        cutoff = week_monday(rows[0].week) - timedelta(weeks=self.retention_weeks)
        old = [r.week for r in rows if week_monday(r.week) <= cutoff]
        with self._db:
            self._db.executemany("DELETE FROM weeks WHERE patient_id = ? AND week = ?",
                                 [(patient_id, w) for w in old])
        return old

    def delete_patient(self, patient_id: str) -> int:
        check_patient_id(patient_id)
        with self._db:
            return self._db.execute("DELETE FROM weeks WHERE patient_id = ?",
                                    (patient_id,)).rowcount

    def patients(self) -> list[str]:
        """Maintenance only (rebuild / sync); never exposed to the agent."""
        return [r[0] for r in self._db.execute(
            "SELECT DISTINCT patient_id FROM weeks ORDER BY patient_id")]

    @staticmethod
    def _row(r) -> WeekRecord:
        return WeekRecord(r[0], r[1], r[2], r[3], r[4], r[5], r[6], r[7], r[8], r[9], r[10],
                          json.loads(r[11]), json.loads(r[12]), json.loads(r[13]), r[14])
