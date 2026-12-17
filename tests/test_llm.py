"""LLM wrapper tests. Fully offline: the Gemini SDK client is replaced by a fake."""

from types import SimpleNamespace

import httpx
import pytest

from agent import config
from agent import llm as llm_mod
from agent.llm import GeminiLLM, LLMError, MockLLM, ScriptedLLM, backoff_delay, get_llm


@pytest.fixture(autouse=True)
def fresh_rate_limit_clock(monkeypatch):
    monkeypatch.setattr(llm_mod, "_LAST_GEMINI_CALL", [])
    monkeypatch.setattr(llm_mod, "_UNAVAILABLE_UNTIL", {})


def test_mock_llm_records_calls():
    llm = MockLLM(lambda p: p.upper())
    assert llm.complete("hi", system="s") == "HI"
    assert llm.calls[0].prompt == "hi" and llm.calls[0].system == "s"


def test_scripted_llm_in_order_then_raises():
    llm = ScriptedLLM(["one", "two"])
    assert [llm.complete("a"), llm.complete("b")] == ["one", "two"]
    with pytest.raises(LLMError):
        llm.complete("c")


def test_get_llm_defaults_to_mock(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "mock")
    assert isinstance(get_llm(mock_responder=lambda p: "ok"), MockLLM)


def test_get_llm_rejects_unknown_provider():
    with pytest.raises(LLMError):
        get_llm("nope", mock_responder=lambda p: "ok")


def test_model_name_comes_from_config():
    assert GeminiLLM(client=object()).model == config.GEMINI_MODEL


def test_gemini_without_key_fails_clearly(monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    with pytest.raises(LLMError, match="GEMINI_API_KEY"):
        GeminiLLM()


# ---- fake google-genai client ----------------------------------------------------------------

class RateLimited(Exception):
    code = 429  # same attribute google.genai.errors.APIError uses


class Overloaded(Exception):
    code = 503  # "model is currently experiencing high demand"


class ServerBroke(Exception):
    code = 500


class FakeModels:
    def __init__(self, outcomes):
        self.outcomes = list(outcomes)
        self.requests = []

    def generate_content(self, **kwargs):
        self.requests.append(kwargs)
        outcome = self.outcomes.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return SimpleNamespace(text=outcome)


def make_gemini(outcomes, **kw):
    models = FakeModels(outcomes)
    sleeps: list[float] = []
    client = SimpleNamespace(models=models)
    kw.setdefault("fallback_models", [])
    llm = GeminiLLM(client=client, sleep=sleeps.append, log=lambda msg: None, **kw)
    return llm, models, sleeps


def test_gemini_retries_503_overloaded(monkeypatch):
    monkeypatch.setattr(llm_mod.random, "uniform", lambda a, b: 0.0)
    llm, models, sleeps = make_gemini([Overloaded(), "ok"], base_delay_s=2.0)
    assert llm.complete("p") == "ok" and sleeps == [2.0]


def test_gemini_falls_back_to_next_model_when_primary_stays_overloaded():
    llm, models, _ = make_gemini([Overloaded(), Overloaded(), "from fallback"],
                                 model="primary", fallback_models=["backup"], max_attempts=2)
    assert llm.complete("p") == "from fallback"
    assert [r["model"] for r in models.requests] == ["primary", "primary", "backup"]
    assert llm.calls[0].model == "backup"  # audit trail records who answered


def test_overloaded_model_is_skipped_on_next_call():
    llm, models, _ = make_gemini([Overloaded(), Overloaded(), "first", "second"],
                                 model="primary", fallback_models=["backup"], max_attempts=2)
    llm.complete("1")
    llm.complete("2")
    assert [r["model"] for r in models.requests] == ["primary", "primary", "backup", "backup"]


def test_when_all_models_cool_down_the_oldest_failure_is_retried_first(monkeypatch):
    now = llm_mod.time.monotonic()
    monkeypatch.setattr(llm_mod, "_UNAVAILABLE_UNTIL",
                        {"a": now + 100, "b": now + 500, "c": now + 300})
    llm, models, _ = make_gemini(["ok"], model="a", fallback_models=["b", "c"])
    llm.complete("p")
    assert [r["model"] for r in models.requests] == ["a"]


def test_gemini_raises_when_all_models_exhausted():
    llm, models, _ = make_gemini([Overloaded()] * 4, model="a", fallback_models=["b"],
                                 max_attempts=2)
    with pytest.raises(Overloaded):
        llm.complete("p")
    assert len(models.requests) == 4


def test_gemini_does_not_fall_back_on_non_retryable_error():
    llm, models, _ = make_gemini([ServerBroke()], model="a", fallback_models=["b"])
    with pytest.raises(ServerBroke):
        llm.complete("p")
    assert len(models.requests) == 1


def test_gemini_returns_text_and_records_call():
    llm, models, sleeps = make_gemini(["hello"])
    assert llm.complete("prompt") == "hello"
    req = models.requests[0]
    assert req["model"] == config.GEMINI_MODEL and req["contents"] == "prompt"
    assert req["config"].temperature == config.LLM_TEMPERATURE
    assert len(llm.calls) == 1 and sleeps == []


def test_gemini_passes_system_instruction():
    llm, models, _ = make_gemini(["ok"])
    llm.complete("p", system="be careful")
    assert models.requests[0]["config"].system_instruction == "be careful"


def test_gemini_retries_429_with_exponential_backoff(monkeypatch):
    monkeypatch.setattr(llm_mod.random, "uniform", lambda a, b: 0.0)  # no jitter
    llm, models, sleeps = make_gemini([RateLimited(), RateLimited(), "finally"],
                                      base_delay_s=2.0)
    assert llm.complete("p") == "finally"
    assert sleeps == [2.0, 4.0] and len(models.requests) == 3


def test_gemini_gives_up_after_max_attempts():
    llm, models, sleeps = make_gemini([RateLimited()] * 3, max_attempts=3)
    with pytest.raises(RateLimited):
        llm.complete("p")
    assert len(models.requests) == 3 and len(sleeps) == 2


def test_gemini_does_not_retry_other_errors():
    llm, models, sleeps = make_gemini([ServerBroke()])
    with pytest.raises(ServerBroke):
        llm.complete("p")
    assert len(models.requests) == 1 and sleeps == []


def test_gemini_empty_response_raises():
    llm, _, _ = make_gemini([""])
    with pytest.raises(LLMError, match="no text"):
        llm.complete("p")


def test_backoff_is_capped(monkeypatch):
    monkeypatch.setattr(llm_mod.random, "uniform", lambda a, b: 0.0)
    assert backoff_delay(10, base=2.0, cap=60.0) == 60.0


def test_min_interval_spaces_out_calls():
    llm, _, sleeps = make_gemini(["a", "b"], min_interval_s=6.0)
    llm.complete("1")
    llm.complete("2")
    assert len(sleeps) == 1 and 5.0 < sleeps[0] <= 6.0


def test_get_llm_no_fallback_pins_the_model(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "test-key-not-real")
    pinned = get_llm("gemini", model="gemini-x", fallback=False)
    assert pinned.model == "gemini-x" and pinned.fallback_models == []
    default = get_llm("gemini")
    assert default.model == config.GEMINI_MODEL
    assert default.fallback_models == config.GEMINI_FALLBACK_MODELS


def test_pinned_model_raises_instead_of_switching():
    llm, models, _ = make_gemini([Overloaded(), Overloaded()], model="only",
                                 fallback_models=[], max_attempts=2)
    with pytest.raises(Overloaded):
        llm.complete("p")
    assert {r["model"] for r in models.requests} == {"only"}


def test_gemini_records_token_usage_and_latency():
    usage = SimpleNamespace(prompt_token_count=1200, candidates_token_count=80,
                            thoughts_token_count=300)
    models = FakeModels([])
    models.generate_content = lambda **kw: SimpleNamespace(text="ok", usage_metadata=usage)
    llm = GeminiLLM(client=SimpleNamespace(models=models), sleep=lambda s: None,
                    log=lambda m: None, fallback_models=[])
    llm.complete("p")
    call = llm.calls[0]
    assert (call.prompt_tokens, call.output_tokens, call.thinking_tokens) == (1200, 80, 300)
    assert call.latency_ms is not None and call.latency_ms >= 0


def test_missing_usage_metadata_gives_none_not_crash():
    llm, _, _ = make_gemini(["ok"])
    llm.complete("p")
    assert llm.calls[0].prompt_tokens is None


def test_temperature_comes_from_config():
    from agent.config import load_config

    assert config.LLM_TEMPERATURE == load_config()["llm"]["temperature"]
    llm, models, _ = make_gemini(["ok"], temperature=0.0)
    llm.complete("p")
    assert models.requests[0]["config"].temperature == 0.0


def test_gemini_retries_a_dropped_connection(monkeypatch):
    """The laptop slept mid-request: httpx raised RemoteProtocolError. Retry on the same model."""
    monkeypatch.setattr(llm_mod.random, "uniform", lambda a, b: 0.0)
    dropped = httpx.RemoteProtocolError("Server disconnected without sending a response.")
    llm, models, sleeps = make_gemini([dropped, httpx.ConnectError("refused"), "ok"],
                                      base_delay_s=2.0)
    assert llm.complete("p") == "ok"
    assert sleeps == [2.0, 4.0] and len(models.requests) == 3


def test_connection_error_neither_cools_down_nor_switches_model(monkeypatch):
    monkeypatch.setattr(llm_mod, "_UNAVAILABLE_UNTIL", {})
    dropped = httpx.RemoteProtocolError("Server disconnected without sending a response.")
    llm, models, _ = make_gemini([dropped, dropped], model="primary",
                                 fallback_models=["backup"], max_attempts=2)
    with pytest.raises(httpx.RemoteProtocolError):
        llm.complete("p")
    assert [r["model"] for r in models.requests] == ["primary", "primary"]
    assert llm_mod._UNAVAILABLE_UNTIL == {}


def test_is_retryable_classification():
    assert llm_mod.is_retryable(Overloaded()) and llm_mod.is_model_unavailable(Overloaded())
    assert llm_mod.is_retryable(httpx.ReadTimeout("slow"))
    assert not llm_mod.is_model_unavailable(httpx.ReadTimeout("slow"))
    assert not llm_mod.is_retryable(ServerBroke()) and not llm_mod.is_retryable(ValueError())
