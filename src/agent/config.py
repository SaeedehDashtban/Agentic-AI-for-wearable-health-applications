"""Central configuration, loaded from ``agent.toml``
(one file: model, temperature, limits, thresholds).

Precedence: environment variables (LLM_PROVIDER, LLM_MODEL, TECHNOHEALTH_*, SANDBOX_API_KEY) >
the TOML file (``AGENT_CONFIG`` env or ``--config`` path, else ``src/agent/agent.toml``).
The module-level names below are kept for existing code; new code can use ``load_config()``.
"""

from __future__ import annotations

import os
import tomllib
from functools import cache
from pathlib import Path

try:  # make .env values (e.g. LLM_MODEL) visible before reading them below
    from dotenv import load_dotenv

    load_dotenv()
except ImportError:  # pragma: no cover
    pass

DEFAULT_CONFIG = Path(__file__).with_name("agent.toml")


@cache
def load_config(path: str | os.PathLike | None = None) -> dict:
    """The parsed TOML (cached per path). Validation of [rules] happens in ``agent.rules``."""
    chosen = Path(path or os.getenv("AGENT_CONFIG") or DEFAULT_CONFIG)
    with chosen.open("rb") as f:
        data = tomllib.load(f)
    data["_path"] = str(chosen)
    return data


_cfg = load_config()
_llm, _agent, _th = _cfg["llm"], _cfg["agent"], _cfg["technohealth"]

# ---- LLM -----------------------------------------------------------------------------------------
LLM_PROVIDER = os.getenv("LLM_PROVIDER") or _llm["provider"]
GEMINI_MODEL = os.getenv("LLM_MODEL") or _llm["model"]
GEMINI_FALLBACK_MODELS = list(_llm["fallback_models"])
LLM_TEMPERATURE = float(_llm["temperature"])
MODEL_COOLDOWN_S = _llm["model_cooldown_s"]
# 429 = rate limit, 503 = "high demand", 504 = "deadline expired"
RETRYABLE_STATUS_CODES = {429, 503, 504}
RETRY_MAX_ATTEMPTS = _llm["retry_max_attempts"]
RETRY_BASE_DELAY_S = _llm["retry_base_delay_s"]
RETRY_MAX_DELAY_S = _llm["retry_max_delay_s"]
REQUEST_TIMEOUT_S = _llm["request_timeout_s"]
LLM_MIN_CALL_INTERVAL_S = _llm["min_call_interval_s"]
TUTORIAL_CALL_DELAY_S = _llm["tutorial_call_delay_s"]

# ---- agent ---------------------------------------------------------------------------------------
MAX_TOOL_CALLS = _agent["max_tool_calls"]
MAX_NARRATIVE_ATTEMPTS = _agent["max_narrative_attempts"]
MAX_QUESTIONS = _agent["max_questions"]
MODE = os.getenv("AGENT_MODE") or _agent.get("mode", "p1")
if MODE not in ("p1", "p2"):
    raise ValueError(f"[agent] mode must be p1 or p2, not {MODE!r}")
MAX_RELATIONS = _agent.get("max_relations", 5)
TOOL_CALL_BUDGETS = {"investigate": MAX_TOOL_CALLS,
                     "retrieve_context": _agent.get("retrieve_context_budget", 24),
                     "relate_findings": _agent.get("relate_findings_budget", 10)}

# ---- Technohealth / sandbox API (read at call time by HttpTechnohealthClient.from_env) ----------
TECHNOHEALTH_BASE_URL_DEFAULT = _th["base_url"]
SANDBOX_API_KEY_DEFAULT = _th["api_key"]
TECHNOHEALTH_TIMEOUT_S = float(_th["timeout_s"])
TECHNOHEALTH_MAX_ATTEMPTS = _th["max_attempts"]
TECHNOHEALTH_BACKOFF_BASE_S = _th["backoff_base_s"]

# ---- guardrails ----------------------------------------------------------------------------------
FORBIDDEN_PATTERNS = list(_cfg["guardrails"]["forbidden_patterns"])
IMPERATIVE_STARTS = list(_cfg["guardrails"]["imperative_starts"])
