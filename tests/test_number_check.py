from agent.guardrails.number_check import apply_fixes, check_summary_numbers, format_feedback
from agent.prompts.hr_summary import render_summary

FACTS = {
    "resting_hr": 64, "average_hr": 76, "max_hr": 152, "max_hr_day": "Thu",
    "min_hr": 55, "min_hr_day": "Mon", "days": 7,
    "coverage_pct": {d: 100 for d in ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]},
    "days_with_good_coverage": 7, "coverage_threshold_pct": 80,
    "flags": [{"type": "HIGH_HR_EPISODE", "day": "Thu", "start": "14:00",
               "duration_min": 60, "peak_bpm": 152}],
}


def test_correct_summary_has_no_issues():
    assert check_summary_numbers(render_summary(FACTS), FACTS) == []


def test_wrong_max_and_day_are_flagged_and_fixable():
    bad = render_summary(FACTS).replace("Max HR: 152 bpm (Thu)", "Max HR: 118 bpm (Mon)")
    issues = check_summary_numbers(bad, FACTS)
    assert len(issues) == 1 and set(issues[0].fixes) == {("118", "152"), ("Mon", "Thu")}
    assert apply_fixes(bad, format_feedback(issues)) == render_summary(FACTS)


def test_hallucinated_flag_is_removed():
    bad = render_summary(FACTS).replace(
        "Flags:\n", "Flags:\n- LOW_HR_EPISODE on Sat at 02:00: 45 min, lowest 36 bpm\n")
    issues = check_summary_numbers(bad, FACTS)
    assert issues[0].remove
    assert apply_fixes(bad, format_feedback(issues)) == render_summary(FACTS)


def test_wrong_episode_details_are_flagged():
    bad = render_summary(FACTS).replace("at 14:00: 60 min, peak 152", "at 15:00: 30 min, peak 170")
    (issue,) = check_summary_numbers(bad, FACTS)
    assert set(issue.fixes) == {("15:00", "14:00"), ("30", "60"), ("170", "152")}


def test_rounding_within_tolerance_is_accepted():
    ok = render_summary(FACTS).replace("Average HR: 76", "Average HR: 77")
    assert check_summary_numbers(ok, FACTS) == []


def test_unknown_number_in_free_text_is_flagged():
    text = render_summary(FACTS) + "\nThe patient walked 9999 steps."
    issues = check_summary_numbers(text, FACTS)
    assert issues and "9999" in issues[0].problem


def test_removing_last_flag_keeps_format_valid():
    facts = {**FACTS, "flags": []}
    bad = render_summary(FACTS)
    fixed = apply_fixes(bad, format_feedback(check_summary_numbers(bad, facts)))
    assert "Flags:\n- none" in fixed
