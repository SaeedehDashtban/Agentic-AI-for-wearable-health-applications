from agent.tools.hr_stats import build_facts, detect_episodes
from sandbox.synthetic_hr import Event, WeekSpec, generate_week


def test_normal_week_has_no_flags_and_resting_near_baseline():
    facts = build_facts(generate_week(WeekSpec(seed=3, resting_hr=60)))
    assert facts["flags"] == []
    assert abs(facts["resting_hr"] - 60) <= 2
    assert facts["days_with_good_coverage"] == 7


def test_high_episode_detected_with_day_time_duration():
    rows = generate_week(WeekSpec(seed=4, events=(Event("high_hr", 3, 14, 60, 150),)))
    (ep,) = detect_episodes(rows)
    assert ep["type"] == "HIGH_HR_EPISODE" and ep["day"] == "Thu"
    assert ep["start"] == "14:00" and ep["duration_min"] == 60
    assert 147 <= ep["peak_bpm"] <= 153


def test_short_episode_below_30_min_is_ignored():
    rows = generate_week(WeekSpec(seed=5, events=(Event("high_hr", 2, 10, 25, 150),)))
    assert detect_episodes(rows) == []


def test_low_coverage_day_flagged_as_gap():
    rows = generate_week(WeekSpec(seed=6, events=(Event("gap", 1, 8, 720),)))
    facts = build_facts(rows)
    assert {"type": "DATA_GAP", "day": "Tue", "coverage_pct": 50} in facts["flags"]
