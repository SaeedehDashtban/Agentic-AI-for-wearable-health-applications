# Evaluation harness

`python -m agent_eval run [--condition A|B|C|S] [--mode p1|p2]`.

- `runner.py` runs the agent per patient.
- `matching.py` matches findings to labels.
- `errors.py` attributes misses to nodes.
- `report.py` writes the Markdown and JSON report.
