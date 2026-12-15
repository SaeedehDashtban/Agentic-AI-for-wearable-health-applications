# Agent

- **Entry points:** `run.py` (`python -m agent.run`), `review.py` (`python -m agent.review`), `trace_view.py` (`python -m agent.trace_view`).
- **Core:** `graph.py` (runner, routing, `RunContext`), `state.py` (typed state), `agent.toml` (all settings and thresholds) with `config.py`, `rules.py`, `llm.py` (Gemini or mock), `audit.py`, `tracing.py`, `memory.py` (reviewed-week history).
- **Folders:** `nodes/`, `tools/`, `report/`, `prompts/`, `schemas/`.
- **Tutorial-era helpers** used only by `tutorials/`: `evaluation.py`, `guardrails/`, `tools/hr_stats.py`, `prompts/hr_summary.py`.
