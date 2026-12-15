# Integration tests

Need the Docker services: `docker compose up -d`, then `pytest -m integration`. `test_tools_sandbox.py` runs the tools against the mock API; `test_kb_vectordb.py` runs the knowledge store against the `vectordb` server.
