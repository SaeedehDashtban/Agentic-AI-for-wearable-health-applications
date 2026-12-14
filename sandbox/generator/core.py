"""Synthetic 7-day wearable data generator with injected anomalies and ground-truth labels.

Synthetic only: no real patient data, no identifiers. Patterns are plausible, not
physiologically validated. Generation runs in phases so each anomaly is applied where it
belongs causally (e.g. a short night changes sleep, which then changes HR):

    1 sleep schedule  -> 2 steps  -> 3 HR/EDA/skin temp  -> 4 signal anomalies
    -> 5 device wear (charging gaps, missing data) -> 6 medications -> 7 labels + self-check
"""

from __future__ import annotations

import hashlib
import json
import random
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path

from sandbox.models import (
    MODALITY_DEVICE,
    MODALITY_UNITS,
    Device,
    DoseEvent,
    Label,
    Manifest,
    Medication,
    Patient,
    SleepSession,
    WearPeriod,
)

GENERATOR_VERSION = "0.1.0"
MIN_PER_DAY = 1440
MODALITIES = ("heart_rate", "steps", "eda", "skin_temp")


class GenerationError(RuntimeError):
    """Invalid cohort config, or an injected event that is not visible in the data."""


# ---- event catalogue ---------------------------------------------------------------------------

# type -> (is_decoy, expected_flag, severity, modalities)
CATALOGUE: dict[str, tuple[bool, str | None, str | None, list[str]]] = {
    "tachycardia_episode": (False, "HIGH_HR_AT_REST", "urgent-review", ["heart_rate", "steps"]),
    "bradycardia_episode": (False, "LOW_HR_EPISODE", "review", ["heart_rate"]),
    "elevated_resting_hr": (False, "ELEVATED_RESTING_HR", "review", ["heart_rate"]),
    "poor_sleep_streak": (False, "POOR_SLEEP_STREAK", "review", ["sleep"]),
    "missed_medication": (False, "MISSED_MEDICATION", "review", ["dose_event"]),
    "missing_sensor_data": (False, "DATA_GAP", "info", []),  # modalities filled per device
    "sedentary_day": (False, "LOW_ACTIVITY_DAY", "info", ["steps"]),
    "stress_episode": (False, "STRESS_EPISODE", "review", ["eda", "heart_rate", "steps"]),
    "sensor_artifact": (False, "DATA_QUALITY_ISSUE", "info", []),  # modality from params
    # decoys: realistic events that must NOT be flagged (false-alarm tests)
    "exercise_session": (True, None, None, ["heart_rate", "steps"]),
    "late_night": (True, None, None, ["sleep"]),
    "late_dose": (True, None, None, ["dose_event"]),
}
SIGNAL_WINDOW_TYPES = {
    "tachycardia_episode",
    "bradycardia_episode",
    "stress_episode",
    "sensor_artifact",
    "exercise_session",
    "missing_sensor_data",
}


@dataclass
class PatientConfig:
    patient_id: str
    seed: int
    age_band: str = "40-49"
    sex: str = "F"
    baseline_rhr: int = 62
    chronotype_shift_h: float = 0.0
    activity_level: float = 1.0
    sleep_need_h: float = 7.5
    has_medications: bool = False
    events: list[dict] = field(default_factory=list)


@dataclass
class HistoryConfig:
    """Prior weeks generated before ``start`` so each patient has a history (knowledge-base §3).

    Each prior week is generated on its own, with a seed derived from the patient's seed and the
    week offset, and the patient's history events for that week only. The current week is generated
    exactly as without history, so its data does not change.
    """

    weeks: int = 0
    # patient id -> week offset ("-4".."-1") -> events
    events: dict[str, dict[str, list[dict]]] = field(default_factory=dict)


@dataclass
class CohortConfig:
    cohort: str
    start: datetime
    days: int
    patients: list[PatientConfig]
    sha256: str
    history: HistoryConfig = field(default_factory=HistoryConfig)


def load_cohort(path: str | Path) -> CohortConfig:
    raw = Path(path).read_bytes()
    cfg = json.loads(raw)
    start = datetime.fromisoformat(cfg["start_utc"].replace("Z", "+00:00"))
    if start.tzinfo is None or start.utcoffset() != timedelta(0):
        raise GenerationError("start_utc must be UTC")
    patients = [PatientConfig(**p) for p in cfg["patients"]]
    ids = [p.patient_id for p in patients]
    if len(set(ids)) != len(ids):
        raise GenerationError("duplicate patient_id in cohort")
    hist_raw = cfg.get("history") or {}
    history = HistoryConfig(int(hist_raw.get("weeks", 0)), hist_raw.get("events", {}))
    if history.weeks and int(cfg.get("days", 7)) != 7:
        raise GenerationError("history weeks need a 7-day current window")
    for pid, by_offset in history.events.items():
        if pid not in ids:
            raise GenerationError(f"history events for unknown patient {pid}")
        for off in by_offset:
            if not -history.weeks <= int(off) <= -1:
                raise GenerationError(f"{pid}: history offset {off} outside -{history.weeks}..-1")
    return CohortConfig(
        cfg["cohort"], start, int(cfg.get("days", 7)), patients, hashlib.sha256(raw).hexdigest(),
        history,
    )


# ---- generation ---------------------------------------------------------------------------------


@dataclass
class PatientData:
    patient: Patient
    devices: list[Device]
    wear_periods: list[WearPeriod]
    observations: list[dict]  # rows for observations.csv
    sleep_sessions: list[SleepSession]
    medications: list[Medication]
    dose_events: list[DoseEvent]
    labels: list[Label]


class _Gen:
    """Generates one patient. Arrays are indexed by minute since the window start."""

    def __init__(self, pc: PatientConfig, start: datetime, days: int):
        self.pc, self.start, self.days = pc, start, days
        self.n = days * MIN_PER_DAY
        self.rng = random.Random(pc.seed)
        self.events = [dict(e) for e in pc.events]
        self._validate_events()

    # -- helpers --
    def t(self, minute: int) -> datetime:
        return self.start + timedelta(minutes=minute)

    def weekday(self, day: int) -> int:
        return (self.start + timedelta(days=day)).weekday()

    @staticmethod
    def at(day: int, hour: float) -> int:
        return day * MIN_PER_DAY + round(hour * 60)

    def window(self, ev: dict) -> tuple[int, int]:
        s = self.at(ev["day"], ev["start_hour"])
        return s, s + int(ev["duration_min"])

    def _validate_events(self) -> None:
        windows = []
        for ev in self.events:
            if ev.get("type") not in CATALOGUE:
                raise GenerationError(f"{self.pc.patient_id}: unknown event type {ev.get('type')}")
            day = ev.get("day", ev.get("start_night", ev.get("night", 0)))
            days = ev.get("days", [day])
            if any(not 0 <= d < self.days for d in days):
                raise GenerationError(f"{self.pc.patient_id}: {ev['type']} day out of range")
            if ev["type"] in ("missed_medication", "late_dose") and not self.pc.has_medications:
                raise GenerationError(f"{self.pc.patient_id}: {ev['type']} needs has_medications")
            if ev["type"] in SIGNAL_WINDOW_TYPES:
                windows.append((*self.window(ev), ev["type"]))
        windows.sort()
        for (_s1, e1, t1), (s2, _, t2) in zip(windows, windows[1:], strict=False):
            if s2 < e1:
                raise GenerationError(f"{self.pc.patient_id}: {t1} and {t2} windows overlap")

    def of_type(self, *types: str) -> list[dict]:
        return [e for e in self.events if e["type"] in types]

    # -- phase 1: sleep --
    def sleep_schedule(self) -> None:
        pc, rng = self.pc, self.rng
        poor = {
            n: ev
            for ev in self.of_type("poor_sleep_streak")
            for n in range(ev["start_night"], ev["start_night"] + ev["nights"])
        }
        late = {ev["night"]: ev for ev in self.of_type("late_night")}
        self.plan = []
        for night in range(-1, self.days):
            weekend = self.weekday(night) in (4, 5)  # Fri/Sat nights: later bedtime
            bed_h = 23 + pc.chronotype_shift_h + (0.75 if weekend else 0) + rng.gauss(0, 0.4)
            dur_h = pc.sleep_need_h + rng.gauss(0, 0.5)
            if night in poor:
                dur_h = rng.uniform(3.8, poor[night].get("max_hours", 5.0) - 0.4)
                bed_h += 7.5 - dur_h  # goes to bed later, wakes at a similar time
            elif night in late:
                dur_h = late[night].get("hours", 5.5)
                bed_h += 1.5
            bed = night * MIN_PER_DAY + round(bed_h * 60)
            self.plan.append({"night": night, "bed": bed, "wake": bed + round(dur_h * 60)})
        self.asleep = [False] * self.n
        for p in self.plan:
            for m in range(max(p["bed"], 0), min(p["wake"], self.n)):
                self.asleep[m] = True

    def sleep_sessions(self) -> list[SleepSession]:
        out = []
        for p in self.plan:
            if p["night"] >= self.days - 1:  # ends after the window: not a complete session
                continue
            in_bed = p["wake"] - p["bed"]
            awake = round(in_bed * self.rng.uniform(0.05, 0.10))
            asleep = in_bed - awake
            deep = round(asleep * self.rng.uniform(0.14, 0.20))
            rem = round(asleep * self.rng.uniform(0.19, 0.25))
            out.append(
                SleepSession(
                    night_of=(self.start + timedelta(days=p["night"])).date(),
                    start_utc=self.t(p["bed"]),
                    end_utc=self.t(p["wake"]),
                    minutes_asleep=asleep,
                    minutes_awake=awake,
                    deep_min=deep,
                    light_min=asleep - deep - rem,
                    rem_min=rem,
                    efficiency_pct=round(100 * asleep / in_bed, 1),
                )
            )
        return out

    # -- phase 2: steps --
    def steps_signal(self) -> None:
        rng, lvl = self.rng, self.pc.activity_level
        steps = [0.0] * self.n
        for m in range(self.n):
            if not self.asleep[m] and rng.random() < 0.15:
                steps[m] = rng.uniform(5, 40)
        for day in range(self.days):
            if self.weekday(day) < 5:
                bouts = [(self.at(day, 8.0), 25), (self.at(day, 17.5), 25)]  # commute
            else:
                bouts = [(self.at(day, rng.uniform(10, 15)), 50)]  # weekend walk
            for s, dur in bouts:
                for m in range(s, min(s + dur, self.n)):
                    if not self.asleep[m]:
                        steps[m] = rng.gauss(95, 10)
        steps = [v * lvl for v in steps]
        for ev in self.of_type("sedentary_day"):
            for m in range(self.at(ev["day"], 0), self.at(ev["day"] + 1, 0)):
                steps[m] *= 0.08
        for ev in self.of_type("exercise_session"):
            s, e = self.window(ev)
            for m in range(s, e):
                steps[m] = rng.gauss(140, 8)
        for ev in self.of_type("tachycardia_episode", "stress_episode"):
            s, e = self.window(ev)  # these happen at rest
            for m in range(s, e):
                steps[m] = 0.0
        self.steps = [max(0.0, v) for v in steps]

    # -- phase 3: HR / EDA / skin temperature --
    def physiology(self) -> None:
        rng, rhr = self.rng, self.pc.baseline_rhr
        self.hr, self.eda, self.temp = [0.0] * self.n, [0.0] * self.n, [0.0] * self.n
        drive = 0.0
        for m in range(self.n):
            drive = 0.7 * drive + 0.3 * self.steps[m]  # HR follows activity with a lag
            if self.asleep[m]:
                self.hr[m] = rhr + rng.gauss(0, 2)
                self.eda[m] = 1.2 + rng.gauss(0, 0.1)
                self.temp[m] = 34.6 + rng.gauss(0, 0.15)
            else:
                self.hr[m] = rhr + 14 + 0.3 * drive + rng.gauss(0, 3)
                self.eda[m] = 2.0 + 0.004 * drive + rng.gauss(0, 0.15)
                self.temp[m] = 33.2 + rng.gauss(0, 0.2)
        for ev in self.of_type("exercise_session"):  # high HR, fully explained by activity
            s, e = self.window(ev)
            for m in range(s, e):
                self.hr[m] = rhr + 75 + rng.uniform(-4, 4)
        self.quality = {mod: ["ok"] * self.n for mod in MODALITIES}

    # -- phase 4: signal anomalies --
    def signal_anomalies(self) -> None:
        rng = self.rng
        for ev in self.of_type("tachycardia_episode"):
            s, e = self.window(ev)
            for m in range(s, e):
                self.hr[m] = ev["bpm"] + rng.uniform(-3, 3)
        for ev in self.of_type("bradycardia_episode"):
            s, e = self.window(ev)
            for m in range(s, e):
                self.hr[m] = ev["bpm"] + rng.uniform(-1.5, 1.5)
        for ev in self.of_type("elevated_resting_hr"):
            for d in ev["days"]:
                for m in range(self.at(d, 0), self.at(d, 6)):
                    self.hr[m] += ev["delta_bpm"]
        for ev in self.of_type("stress_episode"):
            s, e = self.window(ev)
            for m in range(s, e):
                self.hr[m] += 22
                self.eda[m] += 3.0 + rng.uniform(0, 0.5)
        series = {
            "heart_rate": self.hr,
            "steps": self.steps,
            "eda": self.eda,
            "skin_temp": self.temp,
        }
        for ev in self.of_type("sensor_artifact"):
            s, e = self.window(ev)
            values = series[ev["modality"]]
            for m in range(s, e):
                if ev["kind"] == "flatline":
                    values[m] = values[s]
                elif ev["kind"] == "spike" and (m - s) % 5 == 0:
                    values[m] *= 3
                self.quality[ev["modality"]][m] = "artifact"

    # -- phase 5: device wear --
    def wear(self) -> None:
        busy = [self.window(ev) for ev in self.events if ev["type"] in SIGNAL_WINDOW_TYPES]
        self.on = {"fitbit": [True] * self.n, "empatica": [True] * self.n}
        gaps = {"fitbit": (19.0, 21.0, 30, 45), "empatica": (12.0, 14.0, 45, 60)}  # daily charging
        for device, (h0, h1, d0, d1) in gaps.items():
            for day in range(self.days):
                s = e = 0
                for _ in range(50):  # keep normal gaps away from labelled windows
                    s = self.at(day, self.rng.uniform(h0, h1))
                    e = s + self.rng.randint(d0, d1)
                    if all(e <= bs or s >= be for bs, be in busy):
                        break
                for m in range(s, min(e, self.n)):
                    self.on[device][m] = False
        for ev in self.of_type("missing_sensor_data"):
            s, e = self.window(ev)
            for m in range(s, min(e, self.n)):
                self.on[ev["device"]][m] = False

    def wear_periods(self) -> list[WearPeriod]:
        out = []
        for device, mask in self.on.items():
            m = 0
            while m < self.n:
                if mask[m]:
                    s = m
                    while m < self.n and mask[m]:
                        m += 1
                    out.append(
                        WearPeriod(
                            device_id=self.device_id(device), on_utc=self.t(s), off_utc=self.t(m)
                        )
                    )
                m += 1
        return out

    def device_id(self, vendor: str) -> str:
        return f"{'FB' if vendor == 'fitbit' else 'EMP'}-{self.pc.patient_id[4:]}"

    # -- phase 6: medications --
    def medications(self) -> tuple[list[Medication], list[DoseEvent]]:
        if not self.pc.has_medications:
            return [], []
        med = Medication(med_id="MED-A", name="placeholder-med-a", schedule=["08:00", "20:00"])
        doses = []
        for day in range(self.days):
            for hhmm in med.schedule:
                h, mi = map(int, hhmm.split(":"))
                sched = self.at(day, h + mi / 60)
                delay = min(60, max(0, round(self.rng.gauss(15, 15))))
                doses.append([sched, sched + delay])
        self.missed: dict[int, list[int]] = {}
        for i, ev in enumerate(self.of_type("missed_medication")):
            h, mi = map(int, ev["time"].split(":"))
            first = next(k for k, d in enumerate(doses) if d[0] == self.at(ev["day"], h + mi / 60))
            for k in range(first, first + ev["count"]):
                doses[k][1] = None
            self.missed[i] = [doses[k][0] for k in range(first, first + ev["count"])]
        for ev in self.of_type("late_dose"):
            h, mi = map(int, ev["time"].split(":"))
            k = next(k for k, d in enumerate(doses) if d[0] == self.at(ev["day"], h + mi / 60))
            doses[k][1] = doses[k][0] + ev["delay_min"]
        events = [
            DoseEvent(
                med_id=med.med_id,
                scheduled_utc=self.t(s),
                taken_utc=None if tk is None else self.t(tk),
            )
            for s, tk in doses
        ]
        return [med], events

    # -- phase 7: labels + self-check --
    def labels(self) -> list[Label]:
        out, missed_i = [], 0
        for i, ev in enumerate(self.events, 1):
            typ = ev["type"]
            is_decoy, flag, severity, mods = CATALOGUE[typ]
            if typ in SIGNAL_WINDOW_TYPES:
                s, e = self.window(ev)
            elif typ in ("elevated_resting_hr",):
                s, e = self.at(min(ev["days"]), 0), self.at(max(ev["days"]), 6)
            elif typ == "sedentary_day":
                s, e = self.at(ev["day"], 0), self.at(ev["day"] + 1, 0)
            elif typ == "poor_sleep_streak":
                nights = [
                    p
                    for p in self.plan
                    if ev["start_night"] <= p["night"] < ev["start_night"] + ev["nights"]
                ]
                s, e = nights[0]["bed"], nights[-1]["wake"]
            elif typ == "late_night":
                p = next(p for p in self.plan if p["night"] == ev["night"])
                s, e = p["bed"], p["wake"]
            elif typ == "missed_medication":
                times = self.missed[missed_i]
                missed_i += 1
                s, e = times[0], times[-1] + 1
            else:  # late_dose
                h, mi = map(int, ev["time"].split(":"))
                s = self.at(ev["day"], h + mi / 60)
                e = s + ev["delay_min"]
            if typ == "missing_sensor_data":
                mods = [m for m, d in MODALITY_DEVICE.items() if d == ev["device"]]
            if typ == "sensor_artifact":
                mods = [ev["modality"]]
            params = {k: v for k, v in ev.items() if k != "type"}
            out.append(
                Label(
                    label_id=f"{self.pc.patient_id}-E{i}",
                    type=typ,
                    is_decoy=is_decoy,
                    start_utc=self.t(s),
                    end_utc=self.t(e),
                    modalities=mods,
                    params=params,
                    expected_flag=flag,
                    severity=severity,
                )
            )
        return out

    def self_check(self, sessions: list[SleepSession], doses: list[DoseEvent]) -> None:
        """Every injected event must actually be visible in what the API will serve."""
        pid = self.pc.patient_id

        def fail(msg: str) -> None:
            raise GenerationError(f"{pid}: self-check failed: {msg}")

        def visible(device: str, s: int, e: int) -> bool:
            return all(self.on[device][s:e])

        def mean(xs):
            return sum(xs) / len(xs)

        for ev in self.events:
            typ = ev["type"]
            if typ in (
                "tachycardia_episode",
                "stress_episode",
                "exercise_session",
                "bradycardia_episode",
                "sensor_artifact",
            ):
                s, e = self.window(ev)
                dev = "empatica" if ev.get("modality") in ("eda", "skin_temp") else "fitbit"
                if not visible(dev, s, e) or (
                    typ == "stress_episode" and not visible("empatica", s, e)
                ):
                    fail(f"{typ} window is not fully covered by device wear")
            if typ == "tachycardia_episode":
                s, e = self.window(ev)
                if mean(self.hr[s:e]) < ev["bpm"] - 5 or sum(self.steps[s:e]) > 0:
                    fail("tachycardia not visible at rest")
            elif typ == "bradycardia_episode":
                s, e = self.window(ev)
                if mean(self.hr[s:e]) > ev["bpm"] + 3:
                    fail("bradycardia not visible")
            elif typ == "elevated_resting_hr":
                for d in ev["days"]:
                    night = self.hr[self.at(d, 0) : self.at(d, 6)]
                    if mean(night) < self.pc.baseline_rhr + ev["delta_bpm"] - 4:
                        fail(f"elevated resting HR not visible on day {d}")
            elif typ == "poor_sleep_streak":
                limit = ev.get("max_hours", 5.0) * 60
                nights = [
                    x
                    for x in sessions
                    if 0 <= (x.night_of - self.start.date()).days - ev["start_night"] < ev["nights"]
                ]
                if len(nights) != ev["nights"] or any(x.minutes_asleep >= limit for x in nights):
                    fail("poor sleep streak not visible")
            elif typ == "missed_medication":
                if sum(d.taken_utc is None for d in doses) < ev["count"]:
                    fail("missed doses not visible")
            elif typ == "missing_sensor_data":
                s, e = self.window(ev)
                if any(self.on[ev["device"]][s : min(e, self.n)]):
                    fail("missing-data window still has data")
            elif typ == "sedentary_day":
                d = ev["day"]
                totals = [
                    sum(self.steps[self.at(x, 0) : self.at(x + 1, 0)]) for x in range(self.days)
                ]
                others = sorted(t for x, t in enumerate(totals) if x != d)
                if totals[d] > 0.3 * others[len(others) // 2]:
                    fail("sedentary day not visible")
            elif typ == "stress_episode":
                s, e = self.window(ev)
                if mean(self.eda[s:e]) < 4.0:
                    fail("stress EDA rise not visible")
            elif typ == "exercise_session":
                s, e = self.window(ev)
                if mean(self.hr[s:e]) < 130 or mean(self.steps[s:e]) < 100:
                    fail("exercise decoy should show high HR with high steps")

    def observation_rows(self) -> list[dict]:
        series = {
            "heart_rate": self.hr,
            "steps": self.steps,
            "eda": self.eda,
            "skin_temp": self.temp,
        }
        rows = []
        for m in range(self.n):
            ts = self.t(m).strftime("%Y-%m-%dT%H:%M:%SZ")
            for mod in MODALITIES:
                vendor = MODALITY_DEVICE[mod]
                if not self.on[vendor][m]:
                    continue
                v = series[mod][m]
                value = (
                    round(max(v, 0)) if mod in ("heart_rate", "steps") else round(max(v, 0.05), 2)
                )
                rows.append(
                    {
                        "timestamp_utc": ts,
                        "device_id": self.device_id(vendor),
                        "modality": mod,
                        "value": value,
                        "unit": MODALITY_UNITS[mod],
                        "quality": self.quality[mod][m],
                    }
                )
        return rows

    def run(self) -> PatientData:
        self.sleep_schedule()
        self.steps_signal()
        self.physiology()
        self.signal_anomalies()
        self.wear()
        sessions = self.sleep_sessions()
        meds, doses = self.medications()
        self.self_check(sessions, doses)
        pc = self.pc
        patient = Patient(
            patient_id=pc.patient_id,
            age_band=pc.age_band,
            sex=pc.sex,
            baseline_rhr_bpm=pc.baseline_rhr,
            chronotype_shift_h=pc.chronotype_shift_h,
            activity_level=pc.activity_level,
            has_medications=pc.has_medications,
        )
        devices = [
            Device(
                device_id=self.device_id("fitbit"),
                vendor="fitbit",
                model="fitbit-simulated",
                modalities=["heart_rate", "steps", "sleep"],
            ),
            Device(
                device_id=self.device_id("empatica"),
                vendor="empatica",
                model="empatica-simulated",
                modalities=["eda", "skin_temp"],
            ),
        ]
        return PatientData(
            patient,
            devices,
            self.wear_periods(),
            self.observation_rows(),
            sessions,
            meds,
            doses,
            self.labels(),
        )


def generate_patient(pc: PatientConfig, start: datetime, days: int = 7) -> PatientData:
    return _Gen(pc, start, days).run()


def history_seed(seed: int, offset: int) -> int:
    """Deterministic, distinct seed per (patient seed, week offset)."""
    return int(hashlib.sha256(f"{seed}:{offset}".encode()).hexdigest(), 16) % 2**31


def generate_history(pc: PatientConfig, start: datetime, history: HistoryConfig,
                     ) -> list[tuple[int, PatientData]]:
    """The prior weeks (offset -weeks..-1), oldest first."""
    out = []
    for offset in range(-history.weeks, 0):
        events = history.events.get(pc.patient_id, {}).get(str(offset), [])
        week_pc = PatientConfig(**{**pc.__dict__, "seed": history_seed(pc.seed, offset),
                                   "events": [dict(e) for e in events]})
        out.append((offset, generate_patient(week_pc, start + timedelta(weeks=offset), 7)))
    return out


def prepend_history(current: PatientData, prior: list[tuple[int, PatientData]]) -> PatientData:
    """Prepend prior weeks' rows to the current week's data (labels stay current-week only)."""
    if not prior:
        return current
    weeks = [d for _, d in prior] + [current]
    return PatientData(
        current.patient, current.devices,
        [w for d in weeks for w in d.wear_periods],
        [r for d in weeks for r in d.observations],
        [s for d in weeks for s in d.sleep_sessions],
        current.medications,
        [x for d in weeks for x in d.dose_events],
        current.labels,
    )


# ---- writing ------------------------------------------------------------------------------------


def _iso(dt: datetime) -> str:
    return dt.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _write_csv(path: Path, header: list[str], rows: list[list]) -> None:
    lines = [",".join(header)] + [",".join("" if v is None else str(v) for v in r) for r in rows]
    path.write_text("\n".join(lines) + "\n")


def _dump(path: Path, obj) -> None:
    path.write_text(json.dumps(obj, indent=2, sort_keys=True, default=str) + "\n")


def write_patient(data: PatientData, out_dir: Path) -> None:
    d = out_dir / data.patient.patient_id
    d.mkdir(parents=True, exist_ok=True)
    _dump(d / "patient.json", data.patient.model_dump())
    _dump(d / "devices.json", [x.model_dump() for x in data.devices])
    _dump(d / "medications.json", [x.model_dump() for x in data.medications])
    _dump(d / "labels.json", [x.model_dump(mode="json") for x in data.labels])
    _write_csv(
        d / "observations.csv",
        ["timestamp_utc", "device_id", "modality", "value", "unit", "quality"],
        [
            [r[k] for k in ("timestamp_utc", "device_id", "modality", "value", "unit", "quality")]
            for r in data.observations
        ],
    )
    _write_csv(
        d / "wear_periods.csv",
        ["device_id", "on_utc", "off_utc"],
        [[w.device_id, _iso(w.on_utc), _iso(w.off_utc)] for w in data.wear_periods],
    )
    _write_csv(
        d / "sleep_sessions.csv",
        [
            "night_of",
            "start_utc",
            "end_utc",
            "minutes_asleep",
            "minutes_awake",
            "deep_min",
            "light_min",
            "rem_min",
            "efficiency_pct",
        ],
        [
            [
                s.night_of,
                _iso(s.start_utc),
                _iso(s.end_utc),
                s.minutes_asleep,
                s.minutes_awake,
                s.deep_min,
                s.light_min,
                s.rem_min,
                s.efficiency_pct,
            ]
            for s in data.sleep_sessions
        ],
    )
    _write_csv(
        d / "dose_events.csv",
        ["med_id", "scheduled_utc", "taken_utc"],
        [
            [x.med_id, _iso(x.scheduled_utc), _iso(x.taken_utc) if x.taken_utc else None]
            for x in data.dose_events
        ],
    )


def generate_cohort(cohort_path: str | Path, out_root: str | Path, *,
                    with_history: bool = True) -> Manifest:
    """Generate a cohort. ``with_history=False`` skips the prior weeks (the current week is the
    same either way); tests that do not need history use it to stay fast."""
    cfg = load_cohort(cohort_path)
    if not with_history:
        cfg.history = HistoryConfig()
    out_dir = Path(out_root)
    out_dir.mkdir(parents=True, exist_ok=True)
    for pc in cfg.patients:
        current = generate_patient(pc, cfg.start, cfg.days)
        prior = generate_history(pc, cfg.start, cfg.history)
        write_patient(prepend_history(current, prior), out_dir)
        hist_labels = [{"week_offset": off,
                        "week_start_utc": _iso(cfg.start + timedelta(weeks=off)),
                        **lb.model_dump(mode="json")} for off, d in prior for lb in d.labels]
        hist_path = out_dir / pc.patient_id / "history_labels.json"
        if prior:
            _dump(hist_path, hist_labels)   # prior-week ground truth; never served by the API
        elif hist_path.exists():
            hist_path.unlink()
    manifest = Manifest(
        generator_version=GENERATOR_VERSION,
        cohort=cfg.cohort,
        config_sha256=cfg.sha256,
        start_utc=cfg.start,
        days=cfg.days,
        history_weeks=cfg.history.weeks,
        patients=[p.patient_id for p in cfg.patients],
    )
    _dump(out_dir / "manifest.json", manifest.model_dump(mode="json"))
    return manifest
