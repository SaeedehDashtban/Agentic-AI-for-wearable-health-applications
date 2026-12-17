"""Thin LLM client wrapper. Every LLM call in the project goes through here.

Backends:
- ``MockLLM``: wraps a Python function (prompt -> text). Offline and deterministic; used by tests
  and by the tutorials' simulated LLM.
- ``ScriptedLLM``: returns pre-written responses in order. For unit tests.
- ``GeminiLLM``: Google Gemini via the official ``google-genai`` SDK. Key from GEMINI_API_KEY,
  model from ``agent.config``. Retries 429/503/504 and dropped connections with exponential
  backoff, falls back to the next model on 429/503/504, and can space out calls.

All clients record their calls in ``.calls`` so we can count LLM calls (cost) and audit prompts.
"""

from __future__ import annotations

import os
import random
import sys
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, Protocol

from agent import config


class LLMError(RuntimeError):
    """Raised when an LLM backend cannot return a usable answer."""


@dataclass(frozen=True)
class LLMCall:
    prompt: str
    system: str | None
    response: str
    model: str | None = None  # which model actually answered (audit trail)
    prompt_tokens: int | None = None  # from the provider's usage metadata (None for mocks)
    output_tokens: int | None = None
    thinking_tokens: int | None = None
    latency_ms: float | None = None


class LLMClient(Protocol):
    calls: list[LLMCall]

    def complete(self, prompt: str, *, system: str | None = None) -> str: ...


@dataclass
class MockLLM:
    """Offline LLM backed by a plain function."""

    responder: Callable[[str], str]
    calls: list[LLMCall] = field(default_factory=list)

    def complete(self, prompt: str, *, system: str | None = None) -> str:
        started = time.perf_counter()
        response = self.responder(prompt)
        self.calls.append(LLMCall(prompt, system, response, "mock",
                                  latency_ms=round((time.perf_counter() - started) * 1000, 2)))
        return response


@dataclass
class ScriptedLLM:
    """Returns the given responses in order; raises if it runs out."""

    responses: list[str]
    calls: list[LLMCall] = field(default_factory=list)

    def complete(self, prompt: str, *, system: str | None = None) -> str:
        if len(self.calls) >= len(self.responses):
            raise LLMError("ScriptedLLM ran out of responses")
        response = self.responses[len(self.calls)]
        if isinstance(response, Exception):  # lets tests simulate an LLM outage on any call
            self.calls.append(LLMCall(prompt, system, "", "scripted"))
            raise response
        self.calls.append(LLMCall(prompt, system, response, "scripted", latency_ms=0.0))
        return response


def is_model_unavailable(exc: Exception) -> bool:
    """True for transient HTTP errors from the model service (429 rate limit, 503 overloaded,
    504 timeout). google-genai's ``errors.APIError`` carries the HTTP status in ``.code``.
    These put the model in cooldown and may trigger a fallback to the next model."""
    return getattr(exc, "code", None) in config.RETRYABLE_STATUS_CODES


def is_connection_error(exc: Exception) -> bool:
    """True when the connection itself failed: dropped ("Server disconnected without sending a
    response"), refused, or timed out. google-genai uses httpx and lets these through unwrapped.
    Typical cause: the laptop slept mid-request. Retried with backoff on the same model, since a
    broken connection says nothing about the model's availability (no cooldown, no fallback)."""
    try:
        import httpx
    except ImportError:  # pragma: no cover - httpx is a dependency of google-genai
        return False
    return isinstance(exc, httpx.TransportError)


def is_retryable(exc: Exception) -> bool:
    return is_model_unavailable(exc) or is_connection_error(exc)


def _describe(exc: Exception) -> str:
    code = getattr(exc, "code", None)
    return f"HTTP {code}" if code is not None else type(exc).__name__


def backoff_delay(attempt: int, base: float, cap: float) -> float:
    """Exponential backoff with jitter: base * 2^(attempt-1), plus up to 1 s, capped."""
    return min(base * 2 ** (attempt - 1) + random.uniform(0, 1), cap)


_LAST_GEMINI_CALL: list[float] = []  # process-wide: rate limits are per API key, not per client
_UNAVAILABLE_UNTIL: dict[str, float] = {}  # model -> monotonic time it may be tried again


@dataclass
class GeminiLLM:
    """Google Gemini through ``google-genai``.

    ``client`` and ``sleep`` can be injected so tests run offline without real waits.
    """

    model: str = config.GEMINI_MODEL
    temperature: float = config.LLM_TEMPERATURE
    fallback_models: list[str] = field(default_factory=lambda: list(config.GEMINI_FALLBACK_MODELS))
    min_interval_s: float = 0.0  # minimum spacing between calls
    max_attempts: int = config.RETRY_MAX_ATTEMPTS  # per model
    base_delay_s: float = config.RETRY_BASE_DELAY_S
    max_delay_s: float = config.RETRY_MAX_DELAY_S
    client: Any = None
    sleep: Callable[[float], None] = time.sleep
    # retry/fallback notices, so long waits are visible; stderr keeps stdout clean (review C4)
    log: Callable[[str], None] = field(default=lambda msg: print(msg, file=sys.stderr))
    calls: list[LLMCall] = field(default_factory=list)

    def __post_init__(self) -> None:
        if self.client is None:
            api_key = os.getenv("GEMINI_API_KEY")
            if not api_key:
                raise LLMError("GEMINI_API_KEY is not set (put it in .env)")
            try:
                from google import genai
                from google.genai import types
            except ImportError as exc:  # pragma: no cover - depends on local install
                raise LLMError("LLM_PROVIDER=gemini needs `pip install google-genai`") from exc
            # One retry layer only (ours): switch off the SDK's built-in retries and add a timeout.
            http = types.HttpOptions(timeout=config.REQUEST_TIMEOUT_S * 1000,
                                     retry_options=types.HttpRetryOptions(attempts=1))
            self.client = genai.Client(api_key=api_key, http_options=http)

    def _throttle(self) -> None:
        if self.min_interval_s and _LAST_GEMINI_CALL:
            wait = self.min_interval_s - (time.monotonic() - _LAST_GEMINI_CALL[0])
            if wait > 0:
                self.sleep(wait)

    def _request(self, model: str, prompt: str, system: str | None):
        from google.genai import types

        cfg = types.GenerateContentConfig(temperature=self.temperature,
                                          system_instruction=system or None)
        return self.client.models.generate_content(model=model, contents=prompt, config=cfg)

    def _try_model(self, model: str, prompt: str, system: str | None):
        """Up to ``max_attempts`` tries with exponential backoff on retryable errors."""
        for attempt in range(1, self.max_attempts + 1):
            self._throttle()
            try:
                return self._request(model, prompt, system)
            except Exception as exc:  # SDK raises google.genai.errors.APIError subclasses
                if not is_retryable(exc) or attempt == self.max_attempts:
                    raise
                delay = backoff_delay(attempt, self.base_delay_s, self.max_delay_s)
                self.log(f"  [gemini] {model}: {_describe(exc)}, retry {attempt}/"
                         f"{self.max_attempts - 1} in {delay:.0f}s")
                self.sleep(delay)
            finally:
                _LAST_GEMINI_CALL[:] = [time.monotonic()]
        raise AssertionError("unreachable")  # pragma: no cover

    def complete(self, prompt: str, *, system: str | None = None) -> str:
        started = time.perf_counter()
        chain = [self.model, *[m for m in self.fallback_models if m != self.model]]
        now = time.monotonic()
        # Skip models that just exhausted their retries. If every model is cooling down, try the
        # one whose cooldown ends soonest (it failed longest ago), not simply the last in the list.
        models = [m for m in chain if _UNAVAILABLE_UNTIL.get(m, 0) <= now]
        if not models:
            models = [min(chain, key=lambda m: _UNAVAILABLE_UNTIL.get(m, 0))]
        for i, model in enumerate(models):
            try:
                response = self._try_model(model, prompt, system)
            except Exception as exc:
                if is_model_unavailable(exc):
                    _UNAVAILABLE_UNTIL[model] = time.monotonic() + config.MODEL_COOLDOWN_S
                if is_model_unavailable(exc) and i + 1 < len(models):
                    code = getattr(exc, "code", "?")
                    self.log(f"  [gemini] {model} still unavailable (HTTP {code}); "
                             f"falling back to {models[i + 1]}")
                    continue
                raise
            text = getattr(response, "text", None)
            if not text:
                raise LLMError(f"Gemini ({model}) returned no text (empty or blocked response)")
            usage = getattr(response, "usage_metadata", None)
            self.calls.append(LLMCall(
                prompt, system, text, model,
                prompt_tokens=getattr(usage, "prompt_token_count", None),
                output_tokens=getattr(usage, "candidates_token_count", None),
                thinking_tokens=getattr(usage, "thoughts_token_count", None),
                latency_ms=round((time.perf_counter() - started) * 1000, 2),
            ))
            return text
        raise AssertionError("unreachable")  # pragma: no cover


def get_llm(provider: str | None = None, *, mock_responder: Callable[[str], str] | None = None,
            min_interval_s: float = 0.0, model: str | None = None,
            fallback: bool = True) -> LLMClient:
    """Build the configured client. Defaults to ``LLM_PROVIDER`` from the environment, else mock.

    For Gemini: ``model`` overrides ``config.GEMINI_MODEL``; ``fallback=False`` pins that one
    model (no switching to other models), so every call in an experiment uses the same model.
    """
    try:
        from dotenv import load_dotenv

        load_dotenv()
    except ImportError:  # pragma: no cover
        pass
    provider = (provider or os.getenv("LLM_PROVIDER") or "mock").lower()
    if provider == "mock":
        if mock_responder is None:
            raise LLMError("mock provider needs a mock_responder")
        return MockLLM(mock_responder)
    if provider == "gemini":
        kwargs: dict[str, Any] = {"min_interval_s": min_interval_s,
                                  "temperature": config.LLM_TEMPERATURE}
        if model:
            kwargs["model"] = model
        if not fallback:
            kwargs["fallback_models"] = []
        return GeminiLLM(**kwargs)
    raise LLMError(f"unknown LLM_PROVIDER: {provider!r}")
