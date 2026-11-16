"""Thin LLM client wrapper. Every LLM call in the project goes through here.

Backends:
- ``MockLLM``: wraps a Python function (prompt -> text). Offline and deterministic; used by tests
  and by the tutorials' simulated LLM.
- ``ScriptedLLM``: returns pre-written responses in order. For unit tests.
- ``AnthropicLLM``: real model via the Anthropic SDK (optional dependency, opt-in through .env).

All clients record their calls in ``.calls`` so we can count LLM calls (cost) and audit prompts.
"""

from __future__ import annotations

import os
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Protocol


class LLMError(RuntimeError):
    """Raised when an LLM backend cannot return a usable answer."""


@dataclass(frozen=True)
class LLMCall:
    prompt: str
    system: str | None
    response: str


class LLMClient(Protocol):
    calls: list[LLMCall]

    def complete(self, prompt: str, *, system: str | None = None) -> str: ...


@dataclass
class MockLLM:
    """Offline LLM backed by a plain function."""

    responder: Callable[[str], str]
    calls: list[LLMCall] = field(default_factory=list)

    def complete(self, prompt: str, *, system: str | None = None) -> str:
        response = self.responder(prompt)
        self.calls.append(LLMCall(prompt, system, response))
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
        self.calls.append(LLMCall(prompt, system, response))
        return response


DEFAULT_ANTHROPIC_MODEL = "claude-opus-5-5"


@dataclass
class AnthropicLLM:
    """Real model through the Anthropic SDK. Requires ``pip install anthropic`` and credentials."""

    model: str = DEFAULT_ANTHROPIC_MODEL
    effort: str = "medium"
    max_tokens: int = 16000
    calls: list[LLMCall] = field(default_factory=list)

    def __post_init__(self) -> None:
        try:
            import anthropic
        except ImportError as exc:  # pragma: no cover - depends on local install
            raise LLMError("LLM_PROVIDER=anthropic needs `pip install anthropic`") from exc
        self._client = anthropic.Anthropic()

    def complete(self, prompt: str, *, system: str | None = None) -> str:  # pragma: no cover
        kwargs: dict = {
            "model": self.model,
            "max_tokens": self.max_tokens,
            "messages": [{"role": "user", "content": prompt}],
            "output_config": {"effort": self.effort},
            # Server-side fallback: if the model declines, the API retries on a fallback model.
            "betas": ["server-side-fallback-2026-07-01"],
            "fallbacks": "default",
        }
        if system:
            kwargs["system"] = system
        response = self._client.beta.messages.create(**kwargs)
        if response.stop_reason == "refusal":
            raise LLMError("model declined the request")
        text = "".join(block.text for block in response.content if block.type == "text")
        self.calls.append(LLMCall(prompt, system, text))
        return text


def get_llm(provider: str | None = None, *, mock_responder: Callable[[str], str] | None = None):
    """Build the configured client. Defaults to ``LLM_PROVIDER`` from the environment, else mock."""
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
    if provider == "anthropic":
        model = os.getenv("LLM_MODEL") or DEFAULT_ANTHROPIC_MODEL
        return AnthropicLLM(model=model)
    raise LLMError(f"unknown LLM_PROVIDER: {provider!r}")
