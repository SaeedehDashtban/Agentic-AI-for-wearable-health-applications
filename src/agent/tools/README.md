# Tools

Read-only, allowlisted per node, typed inputs and outputs, budgets and audit.

- `registry.py`: the gate; it also writes spans and `retrieval` audit events.
- `data_tools.py`: D-1..D-6, the sandbox API.
- `investigation_tools.py`: I-1, the LLM's only tool.
- `knowledge_tools.py`: `search_guidelines` and `get_patient_history`, granted only to P2 code nodes.
- `technohealth.py`: HTTP and local clients.
- `base.py`, `models.py`: types.
- `hr_stats.py`: tutorial helper.
