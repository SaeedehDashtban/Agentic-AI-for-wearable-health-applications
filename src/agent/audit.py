"""Run audit log: one JSON object per line (design R6, §1.5 auditability).

Rule: the audit log records *what was done* (tool, arguments, status, timing, sizes), never the
data that came back. Raw patient data (observation values, sleep sessions, doses) is not written
here and not logged at any level.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path


class AuditLog:
    """Append-only event log. ``path=None`` keeps events in memory only (tests, dry runs)."""

    def __init__(self, path: str | Path | None = None, run_id: str | None = None):
        self.path = Path(path) if path else None
        self.run_id = run_id
        self.events: list[dict] = []
        if self.path:
            self.path.parent.mkdir(parents=True, exist_ok=True)

    def write(self, event: str, **fields) -> dict:
        entry = {
            "ts": datetime.now(UTC).isoformat(timespec="milliseconds"),
            "run_id": self.run_id,
            "event": event,
            **fields,
        }
        self.events.append(entry)
        if self.path:
            with self.path.open("a") as f:
                f.write(json.dumps(entry, default=str) + "\n")
        return entry
