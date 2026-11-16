"""Module 1 tests. All offline: LLMs are mocked."""

from agent.evaluation import aggregate, load_cases, run_condition
from agent.llm import MockLLM, ScriptedLLM
from m1_workflows import decomposed_workflow, direct_generation
from sandbox.simulated_llm import simulated_llm
from sandbox.synthetic_hr import WeekSpec, generate_week, spec_from_dict

ROWS = generate_week(WeekSpec(seed=7))


def test_direct_generation_is_one_call_with_raw_data():
    llm = ScriptedLLM(["summary"])
    result = direct_generation(ROWS, llm)
    assert result.summary == "summary" and len(llm.calls) == 1
    assert "<data_csv>" in llm.calls[0].prompt
    assert llm.calls[0].prompt.count("\n2026-03-") == len(ROWS)  # no silent truncation


def test_workflow_llm_sees_facts_not_raw_data():
    llm = ScriptedLLM(["summary"])
    result = decomposed_workflow(ROWS, llm)
    prompt = llm.calls[0].prompt
    assert len(llm.calls) == 1
    assert "<facts_json>" in prompt and "<data_csv>" not in prompt
    assert [s["step"] for s in result.trace] == [
        "data_quality", "compute_stats", "detect_flags", "llm_write_summary"]


def _report(solve):
    cases = load_cases()
    return run_condition("x", cases, lambda c: generate_week(spec_from_dict(c.spec)),
                         lambda: MockLLM(simulated_llm), solve)


def test_workflow_beats_direct_on_eval_with_simulated_llm():
    direct = aggregate(_report(lambda r, llm: direct_generation(r, llm).summary).results)
    workflow = aggregate(_report(lambda r, llm: decomposed_workflow(r, llm).summary).results)
    assert workflow["fact_accuracy"] == 1.0 and workflow["unsupported_lines"] == 0
    assert direct["fact_accuracy"] < workflow["fact_accuracy"]
