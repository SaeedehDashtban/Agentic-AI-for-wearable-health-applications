"""Central configuration. Change the model or rate-limit settings here, in one place.

``LLM_MODEL`` in .env, if set, overrides ``GEMINI_MODEL`` without editing code.
"""

from __future__ import annotations

import os

try:  # make .env values (e.g. LLM_MODEL) visible before reading them below
    from dotenv import load_dotenv

    load_dotenv()
except ImportError:  # pragma: no cover
    pass

# Gemini model: a stable Flash model on the Gemini API free tier (Google's models and pricing
# pages, Nov 2026). gemini-3.8-flash is newer but returned 503/504 "high demand" on 2026-11-15,
# so gemini-3.6-flash is the default; switch back here when 3.8 is reliable.
GEMINI_MODEL = os.getenv("LLM_MODEL") or "gemini-3.6-flash"

# Tried in order if the primary model stays overloaded/rate-limited after all retries.
# Checked 2026-11-23: 3.5-flash-lite answered; 3.8-flash was overloaded (kept as a last resort);
# gemini-2.5-flash-lite returned 404 "no longer available".
GEMINI_FALLBACK_MODELS = ["gemini-3.5-flash-lite", "gemini-3.8-flash"]
# After a model exhausts its retries, skip it for this long (avoids re-waiting on every call).
MODEL_COOLDOWN_S = 600

# Retry with exponential backoff on transient errors:
# 429 = rate limit, 503 = "model is currently experiencing high demand",
# 504 = "deadline expired" (server too busy to answer in time).
RETRYABLE_STATUS_CODES = {429, 503, 504}
# Demand spikes last longer than a few seconds, so back off generously before falling back.
RETRY_MAX_ATTEMPTS = 5  # attempts per model, including the first
RETRY_BASE_DELAY_S = 5.0  # waits 5, 10, 20, 40 s (+ jitter): ~75 s per model, capped below
RETRY_MAX_DELAY_S = 60.0

# Give up on a single HTTP request after this long (the SDK default has no limit). The SDK also
# sends it to Google as the server deadline, so too low a value causes 504s on big prompts:
# direct generation sends ~2,000 raw readings and the model thinks before answering.
REQUEST_TIMEOUT_S = 300

# Minimum spacing between real LLM calls in the tutorials (free tier has low per-minute limits).
TUTORIAL_CALL_DELAY_S = 6.0

# ---- Technohealth / sandbox API client (src/agent/tools) ----------------------------------------
# Read at call time by HttpTechnohealthClient.from_env(), so .env / environment changes apply.
TECHNOHEALTH_BASE_URL_DEFAULT = "http://127.0.0.1:8000"  # env: TECHNOHEALTH_BASE_URL
SANDBOX_API_KEY_DEFAULT = "local-dev-key"  # env: SANDBOX_API_KEY (dummy, not a secret)
TECHNOHEALTH_TIMEOUT_S = 30.0  # per HTTP request; env: TECHNOHEALTH_TIMEOUT_S
TECHNOHEALTH_MAX_ATTEMPTS = 4  # including the first; retries 429/503/timeouts/connection errors
TECHNOHEALTH_BACKOFF_BASE_S = 1.0  # waits 1, 2, 4 s (+ jitter)

# Tool-call budgets per node (design §3.3): investigate may make at most 4 LLM-requested calls.
TOOL_CALL_BUDGETS = {"investigate": 4}
