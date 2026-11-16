"""Module 2 tests. All offline: LLMs are mocked."""

import m2_reflection as m2
from agent.evaluation import aggregate, load_cases, run_condition
from agent.llm import MockLLM, ScriptedLLM
from agent.prompts.hr_summary import render_summary
from agent.tools.hr_stats import build_facts
from sandbox.simulated_llm import simulated_llm
from sandbox.synthetic_hr import Event, WeekSpec, generate_week, spec_from_dict

ROWS = generate_week(WeekSpec(seed=8, events=(Event("high_hr", 3, 14, 60, 150),)))
FACTS = build_facts(ROWS)
GOOD = render_summary(FACTS)
BAD = GOOD.replace(f"Max HR: {FACTS['max_hr']} bpm", "Max HR: 118 bpm")


def test_external_feedback_fixes_wrong_number():
    llm = MockLLM(simulated_llm)
    result = m2.external_feedback_reflection(BAD, FACTS, llm)
    assert result.summary == GOOD
    assert len(llm.calls) == 1
    assert "[fix: 118 ->" in llm.calls[0].prompt  # feedback came from code, not the LLM


def test_external_feedback_costs_nothing_when_draft_is_correct():
    llm = ScriptedLLM([])
    result = m2.external_feedback_reflection(GOOD, FACTS, llm)
    assert result.summary == GOOD and llm.calls == []


def test_external_feedback_stops_after_max_rounds():
    llm = ScriptedLLM([BAD, BAD])  # a reviser that never fixes anything
    result = m2.external_feedback_reflection(BAD, FACTS, llm, max_rounds=2)
    assert len(llm.calls) == 2 and result.summary == BAD


def test_self_reflection_skips_revision_when_critic_finds_nothing():
    llm = ScriptedLLM(["ISSUES: none"])
    result = m2.self_reflection(GOOD, m2.facts_block(FACTS), llm)
    assert result.summary == GOOD and len(llm.calls) == 1


def test_self_reflection_revises_when_critic_finds_issues():
    llm = ScriptedLLM(['ISSUES:\n- Line "x": wrong', "revised"])
    result = m2.self_reflection(BAD, m2.csv_block(ROWS), llm)
    assert result.summary == "revised"
    assert "<feedback>" in llm.calls[1].prompt


def _accuracy(solve):
    report = run_condition("x", load_cases(), lambda c: generate_week(spec_from_dict(c.spec)),
                           lambda: MockLLM(simulated_llm), solve)
    return aggregate(report.results)


def test_external_feedback_improves_direct_generation_but_self_reflection_does_not():
    base = _accuracy(lambda r, llm: m2.direct_generation(r, llm).summary)
    self_ref = _accuracy(m2.direct_then_self)
    external = _accuracy(m2.direct_then_external)
    assert self_ref["fact_accuracy"] == base["fact_accuracy"]
    assert external["fact_accuracy"] > base["fact_accuracy"]
    assert external["unsupported_lines"] == 0 < base["unsupported_lines"]
