# Tests

`pytest` runs everything offline: a mock or simulated LLM, a hash embedder, temporary stores. `pytest -m integration` needs the running Docker services.

- `conftest.py` generates the cohorts into temporary folders.
- Subfolders mirror `src/`: `agent/`, `agent_eval/`, `knowledge/`, `sandbox/`, `integration/`.
- Top-level `test_*.py` files cover the tutorial helpers.
