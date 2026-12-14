"""Read-only access to a generated cohort on disk.

Deliberately never reads ``labels.json`` (ground truth): the API must not leak answers to the
agent. Data is small (≈40k rows per patient), so each patient is loaded into memory on first use.
"""

from __future__ import annotations

import csv
import json
from collections import defaultdict
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from statistics import mean

from sandbox.models import (
    MODALITY_UNITS,
    SUMMED_MODALITIES,
    AggregatedObservation,
    Coverage,
    DailySummary,
    Device,
    DoseEvent,
    Manifest,
    Medication,
    Observation,
    Patient,
    SleepSession,
    WearPeriod,
)


class NotFound(LookupError):
    pass


def _ts(s: str) -> datetime:
    return datetime.fromisoformat(s.replace("Z", "+00:00"))


def _rows(path: Path) -> list[dict]:
    with path.open(newline="") as f:
        return list(csv.DictReader(f))


class _PatientData:
    def __init__(self, d: Path):
        self.patient = Patient(**json.loads((d / "patient.json").read_text()))
        self.devices = [Device(**x) for x in json.loads((d / "devices.json").read_text())]
        self.medications = [
            Medication(**x) for x in json.loads((d / "medications.json").read_text())
        ]
        self.observations: dict[str, list[Observation]] = defaultdict(list)
        for r in _rows(d / "observations.csv"):
            self.observations[r["modality"]].append(
                Observation(
                    timestamp_utc=_ts(r["timestamp_utc"]),
                    device_id=r["device_id"],
                    modality=r["modality"],
                    value=float(r["value"]),
                    unit=r["unit"],
                    quality=r["quality"],
                )
            )
        self.sleep = [
            SleepSession(
                night_of=date.fromisoformat(r["night_of"]),
                start_utc=_ts(r["start_utc"]),
                end_utc=_ts(r["end_utc"]),
                minutes_asleep=int(r["minutes_asleep"]),
                minutes_awake=int(r["minutes_awake"]),
                deep_min=int(r["deep_min"]),
                light_min=int(r["light_min"]),
                rem_min=int(r["rem_min"]),
                efficiency_pct=float(r["efficiency_pct"]),
            )
            for r in _rows(d / "sleep_sessions.csv")
        ]
        self.doses = [
            DoseEvent(
                med_id=r["med_id"],
                scheduled_utc=_ts(r["scheduled_utc"]),
                taken_utc=_ts(r["taken_utc"]) if r["taken_utc"] else None,
            )
            for r in _rows(d / "dose_events.csv")
        ]
        self.wear = [
            WearPeriod(device_id=r["device_id"], on_utc=_ts(r["on_utc"]), off_utc=_ts(r["off_utc"]))
            for r in _rows(d / "wear_periods.csv")
        ]


class CohortStore:
    def __init__(self, data_dir: str | Path):
        self.root = Path(data_dir)
        manifest_path = self.root / "manifest.json"
        if not manifest_path.exists():
            raise FileNotFoundError(f"no generated cohort at {self.root} (run the generator)")
        self.manifest = Manifest(**json.loads(manifest_path.read_text()))
        self._cache: dict[str, _PatientData] = {}

    def _p(self, patient_id: str) -> _PatientData:
        if patient_id not in self.manifest.patients:
            raise NotFound(patient_id)
        if patient_id not in self._cache:
            self._cache[patient_id] = _PatientData(self.root / patient_id)
        return self._cache[patient_id]

    # -- simple lookups --
    def list_patients(self) -> list[str]:
        return list(self.manifest.patients)

    def patient(self, pid: str) -> Patient:
        return self._p(pid).patient

    def devices(self, pid: str) -> list[Device]:
        return self._p(pid).devices

    def observations(
        self, pid: str, modality: str, start: datetime, end: datetime
    ) -> list[Observation]:
        return [o for o in self._p(pid).observations[modality] if start <= o.timestamp_utc < end]

    def aggregate(
        self, pid: str, modality: str, start: datetime, end: datetime, bucket: timedelta
    ) -> list[AggregatedObservation]:
        obs = self.observations(pid, modality, start, end)
        buckets: dict[datetime, list[float]] = defaultdict(list)
        for o in obs:
            k = start + bucket * ((o.timestamp_utc - start) // bucket)
            buckets[k].append(o.value)
        out, t = [], start
        while t < end:
            vals = buckets.get(t, [])
            span_min = (min(t + bucket, end) - t) / timedelta(minutes=1)
            value = None
            if vals:
                value = round(sum(vals) if modality in SUMMED_MODALITIES else mean(vals), 2)
            out.append(
                AggregatedObservation(
                    bucket_start_utc=t,
                    modality=modality,
                    value=value,
                    unit=MODALITY_UNITS[modality],
                    n_samples=len(vals),
                    coverage_pct=round(100 * len(vals) / span_min, 1),
                )
            )
            t += bucket
        return out

    def sleep(self, pid: str, start: datetime, end: datetime) -> list[SleepSession]:
        return [s for s in self._p(pid).sleep if start <= s.end_utc and s.start_utc < end]

    def medications(self, pid: str, start: datetime, end: datetime):
        p = self._p(pid)
        return p.medications, [d for d in p.doses if start <= d.scheduled_utc < end]

    def wear_periods(self, pid: str, start: datetime, end: datetime) -> list[WearPeriod]:
        return [w for w in self._p(pid).wear if w.on_utc < end and start < w.off_utc]

    # -- derived views --
    @staticmethod
    def _days(start: datetime, end: datetime) -> list[tuple[date, datetime, datetime]]:
        out, d = [], datetime.combine(start.date(), datetime.min.time(), UTC)
        while d < end:
            out.append((d.date(), max(d, start), min(d + timedelta(days=1), end)))
            d += timedelta(days=1)
        return out

    def coverage(self, pid: str, start: datetime, end: datetime) -> list[Coverage]:
        out = []
        for day, s, e in self._days(start, end):
            minutes = (e - s) / timedelta(minutes=1)
            for mod in MODALITY_UNITS:
                n = len(self.observations(pid, mod, s, e))
                out.append(
                    Coverage(day=day, modality=mod, coverage_pct=round(100 * n / minutes, 1))
                )
        return out

    def daily_summary(self, pid: str, start: datetime, end: datetime) -> list[DailySummary]:
        p, out = self._p(pid), []
        for day, s, e in self._days(start, end):
            night_end = datetime.combine(day, datetime.min.time(), UTC) + timedelta(hours=6)
            night = [o.value for o in self.observations(pid, "heart_rate", s, min(e, night_end))]
            hr = self.observations(pid, "heart_rate", s, e)
            steps = self.observations(pid, "steps", s, e)
            sleep = [x.minutes_asleep for x in p.sleep if x.end_utc.date() == day]
            doses = [d for d in p.doses if s <= d.scheduled_utc < e]
            minutes = (e - s) / timedelta(minutes=1)
            out.append(
                DailySummary(
                    day=day,
                    resting_hr_bpm=round(mean(night), 1) if night else None,
                    steps_total=int(sum(o.value for o in steps)) if steps else None,
                    sleep_minutes=sleep[0] if sleep else None,
                    hr_coverage_pct=round(100 * len(hr) / minutes, 1),
                    doses_scheduled=len(doses),
                    doses_taken=sum(d.taken_utc is not None for d in doses),
                )
            )
        return out
