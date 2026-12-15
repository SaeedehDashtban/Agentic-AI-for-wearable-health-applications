# Synthetic data generator

`core.py`: deterministic generation (seeded) in phases (sleep → steps → physiology → anomalies → wear → medication → labels and self-check), plus history weeks. CLI: `python -m sandbox.generator --cohort sandbox/cohorts/default.json [--no-history]`.
