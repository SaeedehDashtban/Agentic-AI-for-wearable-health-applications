# Sandbox (mock Technohealth)

A local, synthetic-only stand-in for the Technohealth platform.

- `generator/`: synthetic cohorts with injected events and labels.
- `api/`: a read-only FastAPI mock.
- `cohorts/`: cohort definitions.
- `models.py`: the data contract.
- `simulated_llm.py`: the offline LLM stand-in used by the agent and tests.
- `synthetic_hr.py`: the tutorial heart-rate generator.

Design: [sandbox.md](../docs/architecture/sandbox.md).
