# Mock Technohealth API

`main.py`: FastAPI app with read-only endpoints, a dummy API key, an audit log and fault injection (`SANDBOX_FAULTS`). `storage.py`: loads a generated cohort and never reads `labels.json`. It runs in Docker (`docker compose up`) on 127.0.0.1:8000.
