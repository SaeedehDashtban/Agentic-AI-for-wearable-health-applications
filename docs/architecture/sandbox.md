# Sandbox design: a local stand-in for Technohealth

**Status:** approved with the default decisions (§10) and **implemented** on 2026-11-23. Decision record: [ADR 0005](../decisions/0005-sandbox-contract-v0.md). Exported API spec: [sandbox-openapi.json](sandbox-openapi.json).

### Quick start
```bash
source .venv/bin/activate && pip install -r requirements.txt
python -m sandbox.generator --cohort sandbox/cohorts/default.json   # -> data/synthetic/default
uvicorn sandbox.api.main:app --reload                               # -> http://localhost:8000/docs
# or, with Docker Desktop running:
docker compose up --build
```
Requests need the header `X-API-Key: local-dev-key`; it's a dummy key, not a security control.

### Implementation notes (differences from the proposal below)
- **Sample cohort:** the committed sample (`data/synthetic/sample`) is **1 patient** (SYN-0009, 1.8 MB), because 10 patients come to about 18 MB. The full default cohort is generated locally and gitignored.
- **Unknown modality:** an unknown modality returns **422** (FastAPI validation), not 400. A window over 7 days or backwards still returns 400.
- **`night_of`:** the date of the evening a night starts; bedtime may fall just after midnight. The first session of the week starts the evening before the window.
- **History weeks (2026-12-14):** the default cohort has a `history` section. It adds **4 prior weeks** (2026-W06..W09) before the current week (W10), so every patient has history for the knowledge base's `patient_history` collection.
  - Each prior week is generated separately, with a seed derived from the patient seed and the week offset, and with that week's hand-written events only. The rows are prepended to the same files.
  - **The current week is byte-identical with or without history** (`tests/sandbox/test_generator.py`), so the v0.1 evaluation is unaffected.
  - Prior-week ground truth goes to `history_labels.json`, never served by the API; `labels.json` stays current-week only.
  - `python -m sandbox.generator --no-history` (or `generate_cohort(..., with_history=False)`) skips the prior weeks. Most tests use that for speed.
- **Code locations:**
  - [sandbox/models.py](../../sandbox/models.py): the contract;
  - [sandbox/generator/](../../sandbox/generator/);
  - [sandbox/cohorts/](../../sandbox/cohorts/);
  - [sandbox/api/](../../sandbox/api/);
  - [src/agent/tools/technohealth.py](../../src/agent/tools/technohealth.py): the client;
  - tests in [tests/sandbox/](../../tests/sandbox/).

---
**Goal:** a local, synthetic-only stand-in for the parts of Technohealth the agent needs. We never touch real systems or real data.

---

## 0. What we know vs. what we assume

We have **no Technohealth schema, API documentation or access**. The only facts available (from `CLAUDE.md`):

| Fact | Source |
|---|---|
| Concordia's modular framework for reproducible precision-healthcare research with heterogeneous wearable data | CLAUDE.md (ICSE 2026 SEIS paper title) |
| Ingests data from different wearables, e.g. **Fitbit, Empatica** | CLAUDE.md |
| Pipeline: **ingest → standardize → analyze** (AI on sleep/activity patterns and rhythmicity) | CLAUDE.md |
| Data focus: **heart rate, steps/activity, sleep**, optionally **EDA / skin temperature** | CLAUDE.md |
| We have no direct access; the mock must sit behind a clean API so the real platform can replace it | CLAUDE.md |

Everything else in this document is a **design assumption**, marked **[A]**. The sandbox therefore defines its own versioned contract (**`v0`**). When the real data model and API are known, only the adapter layer changes (§6): the agent's tools stay the same.

---

## 1. Architecture

```mermaid
flowchart LR
    subgraph GEN["(a) Synthetic data generator (one-shot)"]
        CFG["cohort config<br/>(JSON: patients, seeds,<br/>anomaly scenarios)"] --> G["generate.py"]
    end
    G --> DATA[("data/synthetic/&lt;cohort&gt;/<br/>per-patient files<br/>+ labels.json (ground truth)")]

    subgraph API["(b) Mock Technohealth API (FastAPI, read-only)"]
        R["v0 endpoints<br/>GET only"] --> S["storage layer<br/>(reads files)"]
    end
    DATA --> S

    subgraph AGENT["Agent (src/agent)"]
        T["read-only tools"] --> C["TechnohealthClient<br/>(interface)"]
    end
    C -- "HTTP (sandbox)" --> R
    C -. "later: real Technohealth<br/>adapter" .-> REAL["Technohealth<br/>(not accessible)"]

    DATA -- "labels.json<br/>(eval harness only)" --> EV["eval/"]
```

Key properties:
- **One-way flow.** The generator writes files and the API only reads them. Nothing in the sandbox can modify data (CLAUDE.md rule 3).
- **Ground truth is never served to the agent.** `labels.json` is read only by the eval harness, never by the API, so the agent can't "cheat".
- **The agent talks to an interface, not to the sandbox directly.** `TechnohealthClient` has an HTTP implementation (mock API) and an in-process implementation (fast tests). A future real-platform adapter implements the same interface.

---

## 2. Data model (v0) [A]

Modelled on CLAUDE.md's description: multiple wearables, *standardized* into one format. Every field below is an assumption to confirm with the professor (§9).

### 2.1 Entities

```mermaid
erDiagram
    PATIENT ||--o{ DEVICE : wears
    PATIENT ||--o{ OBSERVATION : has
    DEVICE  ||--o{ OBSERVATION : produces
    PATIENT ||--o{ SLEEP_SESSION : has
    PATIENT ||--o{ MEDICATION : prescribed
    MEDICATION ||--o{ DOSE_EVENT : scheduled
    PATIENT ||--o{ WEAR_PERIOD : has

    PATIENT { string patient_id "SYN-0001 (synthetic)" string age_band "e.g. 40-49" string sex int baseline_rhr_bpm string chronotype }
    DEVICE { string device_id string vendor "fitbit|empatica" string model list modalities }
    OBSERVATION { string patient_id string device_id string modality datetime timestamp_utc float value string unit string quality "ok|artifact|imputed" }
    SLEEP_SESSION { string patient_id date night_of datetime start_utc datetime end_utc int minutes_asleep int minutes_awake int deep_min int light_min int rem_min float efficiency_pct }
    MEDICATION { string med_id string name "generic placeholder" string schedule "e.g. 08:00,20:00" }
    DOSE_EVENT { string med_id datetime scheduled_utc datetime taken_utc "null = missed" string source "app log" }
    WEAR_PERIOD { string device_id datetime on_utc datetime off_utc }
```

- **Observations use a long ("tidy") format**: one row per (patient, device, modality, timestamp, value, unit). This is one plausible shape for a "standardized" multi-device store [A]. It handles new modalities without schema changes and maps easily onto other formats.
- **No personal identifiers.** IDs are `SYN-####`. There are no names, birth dates or locations; only an age band and sex for realism.
- **Medications and dose events are not mentioned in any Technohealth source.** They are included because you asked for "missed meds" anomalies [A]. If Technohealth has no medication data, this entity is dropped or kept as an "external source" (§9, Q4).
- **Clinical notes: not included in v0.** They aren't in the sources, and free text is a prompt-injection and privacy surface. They can be added later as synthetic notes if needed.

### 2.2 Modalities, units and sampling [A]

| Modality | Device | Unit | Stored resolution | Notes |
|---|---|---|---|---|
| `heart_rate` | Fitbit | bpm | 1 min | Assumption; real Fitbit export resolution to be confirmed |
| `steps` | Fitbit | count/min | 1 min | Daily totals derived |
| `sleep` | Fitbit | sessions + stage minutes | per night | Table `SLEEP_SESSION` |
| `eda` | Empatica | µS | 1-min aggregate (mean, max) by default | Raw device rate is much higher; storing raw for 7 days is large. Raw is an optional generator flag [A] |
| `skin_temp` | Empatica | °C | 1-min aggregate | Same as above |
| `dose_event` | app log | event | per scheduled dose | Only if Q4 says meds exist |

**Size check:** 7 days × 1,440 min × 5 modalities ≈ 50k rows per patient as CSV, so it's small enough to commit a sample cohort.

---

## 3. (a) Synthetic data generator

**Location:** `sandbox/generator/` (new package). It supersedes `sandbox/synthetic_hr.py`, which stays unchanged for the Week-1 tutorials.

### 3.1 Realistic daily patterns
Every patient has a profile (resting HR, chronotype, activity level, sleep need), drawn from the cohort config and a per-patient seed:
- **Sleep:** bedtime and wake time vary night to night around the chronotype (±30–60 min). Stages are distributed roughly deep/light/REM, and weekend nights run later.
- **Heart rate:** a day/night rhythm (lower at night), coupled to activity (HR rises with steps, with a lag), plus noise.
- **Steps:** a commute or walk pattern on weekdays, different on weekends, with a sedentary baseline.
- **EDA / skin temperature:** a day/night rhythm. Skin temperature rises during sleep.
- **Wear behaviour:** a short nightly or daily charging gap and occasional brief non-wear. This is *normal* missingness.
- **Medications** (if enabled): a schedule (e.g. 08:00 and 20:00), with normal adherence of about 90–95% and realistic delays.

### 3.2 Injected anomalies (catalogue)
Each scenario is parameterised and saved as a ground-truth label:

| Type | What is injected | Detectable from |
|---|---|---|
| `tachycardia_episode` | HR ≥ threshold for ≥ N min **while steps ≈ 0** (at rest) | HR + steps |
| `bradycardia_episode` | sustained low HR, e.g. at night | HR |
| `elevated_resting_hr` | night-time HR baseline +X bpm for 1–2 days | HR (night) |
| `poor_sleep_streak` | ≥ 3 consecutive nights short (< 5 h) or low efficiency | sleep |
| `missed_medication` | scheduled doses with no `taken` event (single or streak) | dose events |
| `missing_sensor_data` | long non-wear gap or device dropout (one modality silent) | wear periods / coverage |
| `sedentary_day` | steps far below the personal baseline all day | steps |
| `stress_episode` | EDA rise with HR rise, no activity | EDA + HR + steps |
| `sensor_artifact` | flat-line or spikes marked `quality=artifact` | data quality |

**Decoys (must NOT be flagged)** are generated too, to measure false alarms (alert fatigue, R8):
- an exercise session where high HR is explained by high steps;
- a normal charging gap;
- a single late night.

### 3.3 Ground-truth labels
`labels.json` per patient (one entry per injected event or decoy):

```json
{
  "label_id": "SYN-0003-E2",
  "type": "tachycardia_episode",
  "is_decoy": false,
  "start_utc": "2026-03-05T14:00:00Z",
  "end_utc": "2026-03-05T15:00:00Z",
  "modalities": ["heart_rate", "steps"],
  "params": {"target_bpm": 150, "duration_min": 60},
  "expected_flag": "HIGH_HR_EPISODE",
  "severity": "review"
}
```

### 3.4 Cohort and reproducibility
- The **cohort config** (`sandbox/cohorts/*.json`) lists patients, seeds and scenarios. The default cohort has about 10 patients covering every anomaly type at least once, plus a fully normal patient and a "messy data" patient.
- The generator is **deterministic**: same config and seed give identical output. `manifest.json` records the generator version, config hash and creation time.
- **Self-check:** after generating, the generator verifies that every label is present in the data (for example, an injected tachycardia window really exceeds the threshold). This catches generator bugs before they look like agent failures.

### 3.5 Output layout
```
data/synthetic/<cohort>/
  manifest.json
  SYN-0001/
    patient.json  devices.json  wear_periods.csv
    observations.csv  sleep_sessions.csv  dose_events.csv
    labels.json          # ground truth: eval only, never served by the API
```
CSV is the default: readable, diff-able and dependency-free. Parquet can be added later if size becomes an issue.

---

## 4. (b) Mock Technohealth API (FastAPI)

**The endpoints are [A]:** Technohealth's real API is unknown. Design rules:
- **Read-only:** only `GET`, and any other method returns 405.
- **Least privilege:** one patient per request, a maximum 7-day window, allowlisted modalities.
- **Typed:** Pydantic request/response models, which also become the tools' input/output schemas (R4).
- **Versioned:** `/v0/...`, so a later "real-shape" version can sit alongside it.

| Endpoint | Input | Output | Sensitivity |
|---|---|---|---|
| `GET /health` | – | `{status, data_version}` | none |
| `GET /v0/patients` | – | list of synthetic `patient_id`s | low |
| `GET /v0/patients/{id}` | id | profile (age band, sex, baseline params) | medium |
| `GET /v0/patients/{id}/devices` | id | devices and modalities | low |
| `GET /v0/patients/{id}/observations` | id, `modality`, `start`, `end` (≤ 7 days), `resolution` = `1min`/`1h`/`1d` | rows `{timestamp, value, unit, quality}` (paginated) | high |
| `GET /v0/patients/{id}/sleep` | id, `start`, `end` | sleep sessions | high |
| `GET /v0/patients/{id}/medications` | id, `start`, `end` | schedule and dose events | high (only if Q4 = yes) |
| `GET /v0/patients/{id}/coverage` | id, `start`, `end` | per-day, per-modality coverage % and wear periods | medium |
| `GET /v0/patients/{id}/daily-summary` | id, `start`, `end` | per-day aggregates (resting HR, steps, sleep h, coverage) | high |

**Sensitivity labels** describe what the data *would be* on the real platform (personal health data). In the sandbox, everything is synthetic.

Cross-cutting behaviour:
- **Auth stub:** an `X-API-Key` header checked against a local dummy key, to exercise the auth code path. It is not a security control (§7).
- **Audit log:** every request is logged with timestamp, endpoint, parameters, patient id and response size, as JSON lines (R6).
- **Fault injection (off by default):** `SANDBOX_FAULTS=latency,429,503` with a probability. The Gemini runs showed how much retry behaviour matters, so the agent's tools should be tested against it too.
- **Errors:** 404 unknown patient, 422 invalid window, 400 window > 7 days or modality not allowed.
- **Docs:** automatic OpenAPI at `/docs`. The OpenAPI file is exported to `docs/architecture/sandbox-openapi.json` for the presentation.

**Not exposed:** `labels.json`, the generator config, and any write or delete operation.

---

## 5. (c) docker-compose

```yaml
services:
  generator:              # one-shot: writes the synthetic cohort, then exits
    build: .
    command: python -m sandbox.generator --cohort sandbox/cohorts/default.json --out /data
    volumes: ["synthetic-data:/data"]

  mock-api:
    build: .
    command: uvicorn sandbox.api.main:app --host 0.0.0.0 --port 8000
    depends_on:
      generator: {condition: service_completed_successfully}
    volumes: ["synthetic-data:/data:ro"]      # read-only mount
    ports: ["127.0.0.1:8000:8000"]           # localhost only
    environment: [SANDBOX_DATA_DIR=/data, SANDBOX_API_KEY=local-dev-key]
    healthcheck: {test: ["CMD", "python", "-c", "import urllib.request; urllib.request.urlopen('http://localhost:8000/health')"], interval: 10s}

volumes:
  synthetic-data:
```

- A single `Dockerfile` based on `python:3.11-slim` (matches CI) runs as a non-root user.
- **Usage:** `docker compose up --build`, then open `http://localhost:8000/docs`. Regenerate with `docker compose run --rm generator`.
- **Without Docker** (for development): `python -m sandbox.generator ...` and then `uvicorn sandbox.api.main:app --reload`.
- Later services (e.g. Chroma for prototype 2) are added to the same compose file.

---

## 6. Agent integration (adapter)

```python
class TechnohealthClient(Protocol):          # src/agent/tools/technohealth.py
    def list_patients(self) -> list[str]: ...
    def observations(self, patient_id, modality, start, end, resolution) -> list[Observation]: ...
    def sleep(self, patient_id, start, end) -> list[SleepSession]: ...
    def coverage(self, patient_id, start, end) -> Coverage: ...
    ...
```
- `HttpTechnohealthClient` calls the mock API, with retries and backoff like the LLM wrapper.
- `LocalTechnohealthClient` reads the files directly, for fast offline tests.
- Later, `RealTechnohealthClient` maps the real platform's shapes onto these models; nothing else changes.
- The existing `hr_stats` tools are adapted to take `Observation` rows from the client instead of the tutorial CSV.

---

## 7. Safety and privacy controls

| Control | How |
|---|---|
| Synthetic data only (rule 1) | Generator-only data; IDs `SYN-####`; no personal identifiers; real data never loaded |
| Read-only (rule 3) | API has `GET` only; data volume mounted `:ro`; tests assert 405 on writes |
| Least privilege (rule 3) | One patient per request, ≤ 7-day window, modality allowlist |
| Local only | API bound to `127.0.0.1`; no outbound calls from the sandbox |
| No secrets (rule 4) | Dummy API key from env; `.env.example` gets `SANDBOX_API_KEY=` |
| No answer leakage | Ground truth never served by the API |
| Auditability (R6) | JSON-lines request log |

---

## 8. Tests (pytest, all offline)

- **Generator:** deterministic (same seed gives the same bytes); schema-valid; every label detectable (self-check); decoys present; size within budget.
- **API contract:** FastAPI `TestClient`, so no server is needed. Covers every endpoint's shape, 404/400/422, window > 7 days rejected, 405 on POST/PUT/DELETE, labels not reachable, audit log written.
- **Client:** HTTP and local clients return identical data for the same request. Retries are covered with fault injection.
- **Compose smoke test (manual):** `docker compose up`, then `curl localhost:8000/health`.

---

## 9. Unknowns to ask the professor

1. **Data model:** what does Technohealth's standardized format look like (tables, field names, timestamp and timezone conventions, units)? Is there a schema or a sample export?
2. **APIs:** does Technohealth expose an API or data-access layer (REST, Python library, database)? Can we see its signatures?
3. **Sampling and resolution:** at what resolution is each modality stored after standardization (raw, 1 min, epochs)?
4. **Medications and notes:** does Technohealth hold medication or adherence data or clinician notes at all? If not, should the sandbox still simulate them as an external source?
5. **"Analyze" outputs:** which derived results exist (sleep/activity patterns, rhythmicity metrics)? Should the mock API serve them as endpoints?
6. **Devices:** only Fitbit and Empatica, or others? Which models?
7. **Identity and access:** how are participants identified, and what access controls or consent rules apply to tool design?
8. **Anomaly definitions:** which events matter clinically for the summary, and does the professor want specific thresholds or published criteria?
9. **Existing material:** a file `technohealth_agent_prototype.zip` (Downloads, Oct 7) contains a prior prototype with its own long-format signal table. Is it a reference to follow or to ignore? It was not used as a source for this design.

---

## 10. Implementation plan (after approval), in small verifiable steps

| Step | Deliverable | Verify with |
|---|---|---|
| 1 | Pydantic data models (`sandbox/models.py`) + ADR 0005 "sandbox contract v0" | `pytest tests/sandbox/test_models.py` |
| 2 | Generator: patterns only (no anomalies), 1 patient | `python -m sandbox.generator --cohort ... && pytest` |
| 3 | Anomaly and decoy catalogue + labels + self-check | `pytest tests/sandbox/test_generator.py` |
| 4 | Default 10-patient cohort; commit the small sample | file sizes, manifest |
| 5 | FastAPI mock API + audit log + auth stub | `pytest tests/sandbox/test_api.py`; `uvicorn ...` + `/docs` |
| 6 | Fault injection | API tests with faults on |
| 7 | `TechnohealthClient` (HTTP + local) | client parity tests |
| 8 | Dockerfile + docker-compose | `docker compose up --build` + `curl /health` |

**New dependencies:** `fastapi`, `uvicorn`, `httpx` (FastAPI's test client). `pydantic` comes with FastAPI. No pandas or numpy; the standard library is enough at this size.

**Decisions I need you to OK** (my default in brackets):
1. Medications in v0? **[Yes, flagged as an assumption; dropped if Q4 says no]**
2. EDA and skin temperature stored as 1-min aggregates, raw optional? **[Yes]**
3. CSV storage? **[Yes]**
4. Commit a small sample cohort to git (synthetic, about 1–2 MB)? **[Yes]**
5. Leave the zip prototype out until you say otherwise? **[Yes]**
