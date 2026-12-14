"""Match what the agent reported to the generator's ground-truth labels (design §4.2 M1).

Matching rule:
- same type (anomaly type == label.expected_flag; data-quality issue type == label.expected_flag);
- time overlap, with ±30 min tolerance for minute-level events; day-level types
  (ELEVATED_RESTING_HR, LOW_ACTIVITY_DAY, POOR_SLEEP_STREAK) match on overlapping UTC days;
- data-quality items must also share a modality (a Fitbit gap must not match an EDA-gap label);
- each label and each reported item is matched at most once, greedily in time order.
Decoys (is_decoy) are never matched; any reported anomaly overlapping a decoy window is a decoy
false positive.
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path

DAY_LEVEL = frozenset({"ELEVATED_RESTING_HR", "LOW_ACTIVITY_DAY", "POOR_SLEEP_STREAK"})
DQ_TYPES = frozenset({"DATA_GAP", "DATA_QUALITY_ISSUE", "LOW_COVERAGE"})
TOLERANCE = timedelta(minutes=30)
EPS = timedelta(microseconds=1)


def _dt(s: str | datetime) -> datetime:
    return s if isinstance(s, datetime) else datetime.fromisoformat(s.replace("Z", "+00:00"))


@dataclass(frozen=True)
class Label:
    label_id: str
    patient_id: str
    flag: str | None          # expected_flag; None for decoys
    start: datetime
    end: datetime
    is_decoy: bool
    severity: str | None
    gen_type: str             # generator event type (tachycardia_episode, ...)
    modalities: tuple[str, ...] = ()
    params: dict = field(default_factory=dict, compare=False, hash=False)

    @property
    def kind(self) -> str:
        return "decoy" if self.is_decoy else ("dq" if self.flag in DQ_TYPES else "anomaly")


@dataclass(frozen=True)
class Reported:
    item_id: str              # A1 / DQ2
    patient_id: str
    type: str
    start: datetime
    end: datetime
    severity: str | None = None
    modalities: tuple[str, ...] = ()

    @property
    def kind(self) -> str:
        return "dq" if self.type in DQ_TYPES else "anomaly"


def load_labels(cohort_dir: Path, patient_id: str) -> list[Label]:
    path = Path(cohort_dir) / patient_id / "labels.json"
    if not path.exists():
        return []
    return [Label(label_id=x["label_id"], patient_id=patient_id, flag=x["expected_flag"],
                  start=_dt(x["start_utc"]), end=_dt(x["end_utc"]), is_decoy=x["is_decoy"],
                  severity=x.get("severity"), gen_type=x["type"],
                  modalities=tuple(x.get("modalities") or ()), params=x.get("params") or {})
            for x in json.loads(path.read_text())]


def reported_items(report: dict) -> list[Reported]:
    pid = report["patient"]["patient_id"]
    out = [Reported(a["anomaly_id"], pid, a["type"], _dt(a["start_utc"]), _dt(a["end_utc"]),
                    a["severity"]) for a in report["anomalies"]]
    out += [Reported(i["issue_id"], pid, i["type"], _dt(i["start_utc"]), _dt(i["end_utc"]),
                     None, tuple(i.get("modalities") or ())) for i in report["data_quality"]]
    return out


def overlaps(item: Reported, label: Label) -> bool:
    if item.type in DAY_LEVEL:
        return (item.start.date() <= (label.end - EPS).date()
                and label.start.date() <= (item.end - EPS).date())
    return item.start - TOLERANCE < label.end and label.start - TOLERANCE < item.end


def plain_overlap(item: Reported, label: Label) -> bool:
    return item.start < label.end and label.start < item.end


@dataclass
class MatchResult:
    matched: list[tuple[Label, Reported]] = field(default_factory=list)
    missed: list[Label] = field(default_factory=list)          # false negatives
    spurious: list[Reported] = field(default_factory=list)     # false positives
    decoy_hits: list[tuple[Label, Reported]] = field(default_factory=list)


def match(labels: list[Label], items: list[Reported]) -> MatchResult:
    res = MatchResult()
    free = sorted(items, key=lambda r: (r.start, r.item_id))
    for lab in sorted((x for x in labels if not x.is_decoy), key=lambda x: x.start):
        hit = next((r for r in free if r.type == lab.flag and overlaps(r, lab)
                    and (r.kind != "dq" or not lab.modalities or not r.modalities
                         or set(r.modalities) & set(lab.modalities))), None)
        if hit:
            res.matched.append((lab, hit))
            free.remove(hit)
        else:
            res.missed.append(lab)
    res.spurious = free
    for lab in (x for x in labels if x.is_decoy):
        res.decoy_hits += [(lab, r) for r in items if r.kind == "anomaly" and plain_overlap(r, lab)]
    return res


# ---- statistics --------------------------------------------------------------------------------

def wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float] | None:
    """Wilson score 95% interval for k successes out of n (None when n == 0)."""
    if n == 0:
        return None
    p = k / n
    denom = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / denom
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / denom
    return max(0.0, centre - half), min(1.0, centre + half)


@dataclass
class PRF:
    tp: int = 0
    fp: int = 0
    fn: int = 0

    def add(self, other: PRF) -> PRF:
        return PRF(self.tp + other.tp, self.fp + other.fp, self.fn + other.fn)

    @property
    def precision(self) -> float | None:
        return self.tp / (self.tp + self.fp) if self.tp + self.fp else None

    @property
    def recall(self) -> float | None:
        return self.tp / (self.tp + self.fn) if self.tp + self.fn else None

    @property
    def f1(self) -> float | None:
        p, r = self.precision, self.recall
        if p is None or r is None:
            return None
        return 2 * p * r / (p + r) if p + r else 0.0

    def as_dict(self) -> dict:
        return {"tp": self.tp, "fp": self.fp, "fn": self.fn, "precision": self.precision,
                "recall": self.recall, "f1": self.f1,
                "precision_ci": wilson(self.tp, self.tp + self.fp),
                "recall_ci": wilson(self.tp, self.tp + self.fn)}


def prf_by_type(results: list[MatchResult], kind: str) -> dict[str, PRF]:
    """Per-type counts for one kind ('anomaly' or 'dq')."""
    out: dict[str, PRF] = {}
    for r in results:
        for lab, _ in r.matched:
            if lab.kind == kind:
                out.setdefault(lab.flag, PRF()).tp += 1
        for lab in r.missed:
            if lab.kind == kind:
                out.setdefault(lab.flag, PRF()).fn += 1
        for it in r.spurious:
            if it.kind == kind:
                out.setdefault(it.type, PRF()).fp += 1
    return dict(sorted(out.items()))


def total(per_type: dict[str, PRF]) -> PRF:
    acc = PRF()
    for v in per_type.values():
        acc = acc.add(v)
    return acc


def expected_attention(labels: list[Label]) -> str:
    """Max severity of the positive clinical labels; info or none -> routine (design §4.2)."""
    sev = {lab.severity for lab in labels if lab.kind == "anomaly"}
    if "urgent-review" in sev:
        return "urgent-review"
    return "review" if "review" in sev else "routine"
