from agent.evaluation import load_cases, parse_summary, score_case
from agent.prompts.hr_summary import render_summary
from agent.tools.hr_stats import build_facts
from sandbox.synthetic_hr import generate_week, spec_from_dict


def test_five_cases_load():
    cases = load_cases()
    assert len(cases) == 5 and len({c.id for c in cases}) == 5


def test_perfect_summary_scores_full_marks_on_every_case():
    for case in load_cases():
        facts = build_facts(generate_week(spec_from_dict(case.spec)))
        result = score_case(case, render_summary(facts), facts)
        assert result.passed == result.total, (case.id, result.failures)
        assert result.unsupported == 0


def test_missing_flag_and_disclaimer_are_caught():
    case = next(c for c in load_cases() if c.id == "high_hr_thursday")
    facts = build_facts(generate_week(spec_from_dict(case.spec)))
    summary = render_summary({**facts, "flags": []}).replace("Note:", "Comment:")
    result = score_case(case, summary, facts)
    assert any("HIGH_HR_EPISODE" in f for f in result.failures)
    assert "disclaimer" in result.failures


def test_parse_summary_reads_fields():
    parsed = parse_summary("Resting HR: 60 bpm\nMax HR: 120 bpm (Sat)\nFlags:\n- none\n"
                           "Note: Synthetic data. Draft for clinician review; not a diagnosis.")
    assert parsed["resting_hr"] == 60 and parsed["max_hr_day"] == "Sat"
    assert parsed["flags"] == [] and parsed["disclaimer"]
