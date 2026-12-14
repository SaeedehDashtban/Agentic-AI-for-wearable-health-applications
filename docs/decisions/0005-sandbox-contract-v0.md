# ADR 0005: Local sandbox with an assumed "v0" Technohealth contract

- **Status:** accepted (2026-11-23)
- **Context documents:** [docs/architecture/sandbox.md](../architecture/sandbox.md)

## Context
The agent must analyse a patient's week of wearable data from Technohealth. We have no access to Technohealth, and no schema or API documentation. CLAUDE.md gives only the outline: Fitbit and Empatica data, an ingest → standardize → analyze pipeline, heart rate, steps, sleep, and optionally EDA and skin temperature. We must never touch real systems or real data (rules 1 and 3).

## Decision
Build a local sandbox made of three parts:
1. **A synthetic data generator.** It produces 7 days per patient with realistic daily patterns, injected anomalies, **decoys** (events that must not be flagged) and ground-truth labels.
2. **A read-only FastAPI mock API.** It implements our own versioned contract, **v0**, marking every field and endpoint as an assumption.
3. **A `TechnohealthClient` interface** that the agent depends on. It has HTTP and local implementations; a future real-platform adapter would implement the same interface.

Supporting choices:
- **Data format:** long-format observations; CSV storage; 1-minute resolution; EDA and skin temperature stored as 1-minute aggregates.
- **Medications:** included, but flagged as an assumption.
- **Ground truth:** never served by the API.
- **Least privilege:** one patient per request and at most 7 days.
- **Committed data:** a 1-patient sample cohort (1.8 MB).

## Alternatives considered
- **Wait for the real schema before building anything.** Rejected: it blocks agent work for weeks, and the adapter design keeps the cost of switching low.
- **Copy the data format of an existing prototype** (`technohealth_agent_prototype.zip`). Rejected for now: its origin is unknown, and its format is itself only claimed to mirror Technohealth.
- **Use Synthea.** Rejected for now: it targets EHR records, not minute-level wearable signals.
- **Pandas/Parquet storage.** Rejected for now: CSV plus the standard library is enough at about 40k rows per patient and keeps dependencies small.

## Consequences
- **Positive:** the agent and its tools can be built and evaluated end to end, offline, against labelled data, including false-alarm tests via decoys.
- **Negative:** the v0 contract will almost certainly differ from the real one. Everything above the `TechnohealthClient` interface is insulated, but the adapter and possibly some tool semantics will need rework once the real schema is known. The open questions are in sandbox.md §9.
- **Risk:** the synthetic patterns are plausible but not physiologically validated, and the thresholds are illustrative. Results on the sandbox say nothing about clinical performance.
