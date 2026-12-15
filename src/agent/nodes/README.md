# Graph nodes

Pure `(state, ctx) -> updates` functions.

- Loading and data quality: `scope_gate`, `load_patient_week`, `assess_data_quality`.
- Analysis: `analyze_cardio` and `analyzers.py` (activity, sleep, physiology, medication), then `detect_anomalies` (the rules).
- LLM: `investigate` (M3 tool use) and `write_narrative`.
- Report: `report_nodes.py` (assemble, fallback, guardrail, human review).
- P2: `p2_nodes.py` (`relate_findings`, `retrieve_context`).

Helpers: `_timeseries.py`, `_llm_json.py`.
