import pytest

from agent.llm import LLMError, MockLLM, ScriptedLLM, get_llm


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
    monkeypatch.delenv("LLM_PROVIDER", raising=False)
    llm = get_llm(mock_responder=lambda p: "ok")
    assert isinstance(llm, MockLLM)


def test_get_llm_rejects_unknown_provider():
    with pytest.raises(LLMError):
        get_llm("nope", mock_responder=lambda p: "ok")
