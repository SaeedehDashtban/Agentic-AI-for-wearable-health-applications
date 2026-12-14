"""Matching rule, P/R/F1 and Wilson intervals (design §4.2 M1)."""

from datetime import UTC, datetime, timedelta

import pytest

from agent_eval.matching import PRF, Label, Reported, expected_attention, match, wilson

T0 = datetime(2026, 3, 2, 10, 0, tzinfo=UTC)


def lab(flag="HIGH_HR_AT_REST", start=T0, minutes=40, decoy=False, sev="urgent-review",
        mods=(), lid="L1", gen="tachycardia_episode"):
    return Label(lid, "SYN-0001", None if decoy else flag, start,
                 start + timedelta(minutes=minutes), decoy, None if decoy else sev, gen, mods)


def rep(typ="HIGH_HR_AT_REST", start=T0, minutes=40, sev="urgent-review", mods=(), iid="A1"):
    return Reported(iid, "SYN-0001", typ, start, start + timedelta(minutes=minutes), sev, mods)


def test_exact_overlap_matches():
    m = match([lab()], [rep()])
    assert len(m.matched) == 1 and not m.missed and not m.spurious


def test_tolerance_is_30_minutes():
    near = rep(start=T0 + timedelta(minutes=40 + 25))    # 25 min after the label ends
    far = rep(start=T0 + timedelta(minutes=40 + 35))     # 35 min after
    assert match([lab()], [near]).matched
    assert not match([lab()], [far]).matched


def test_type_must_match():
    m = match([lab()], [rep(typ="LOW_HR_EPISODE")])
    assert m.missed and m.spurious


def test_day_level_types_match_on_day():
    label = lab("ELEVATED_RESTING_HR", start=T0.replace(hour=0), minutes=6 * 60)
    item = rep("ELEVATED_RESTING_HR", start=T0.replace(hour=0), minutes=24 * 60)
    other_day = rep("ELEVATED_RESTING_HR", start=T0.replace(hour=0) + timedelta(days=1),
                    minutes=24 * 60)
    assert match([label], [item]).matched
    assert not match([label], [other_day]).matched  # adjacent day, end-exclusive


def test_data_quality_needs_shared_modality():
    gap = lab("DATA_GAP", mods=("eda", "skin_temp"), sev="info")
    assert not match([gap], [rep("DATA_GAP", mods=("heart_rate", "steps"))]).matched
    assert match([gap], [rep("DATA_GAP", mods=("eda",))]).matched


def test_each_label_and_item_matched_once():
    m = match([lab(lid="L1"), lab(lid="L2", start=T0 + timedelta(hours=5))],
              [rep(iid="A1"), rep(iid="A2", start=T0 + timedelta(minutes=5))])
    assert len(m.matched) == 1 and [x.label_id for x in m.missed] == ["L2"]
    assert [x.item_id for x in m.spurious] == ["A2"]


def test_decoys_are_never_matched_and_hits_are_counted():
    decoy = lab(decoy=True, gen="exercise_session", lid="D1")
    m = match([decoy], [rep()])
    assert not m.matched and not m.missed
    assert [d.label_id for d, _ in m.decoy_hits] == ["D1"] and m.spurious


def test_prf_and_wilson():
    p = PRF(tp=9, fp=1, fn=3)
    assert p.precision == pytest.approx(0.9) and p.recall == pytest.approx(0.75)
    assert p.f1 == pytest.approx(2 * 0.9 * 0.75 / 1.65)
    assert PRF().precision is None and PRF().f1 is None
    lo, hi = wilson(10, 10)
    assert hi == pytest.approx(1.0) and lo == pytest.approx(0.722, abs=1e-3)
    lo, hi = wilson(0, 10)
    assert lo == 0.0 and hi == pytest.approx(0.278, abs=1e-3)
    assert wilson(0, 0) is None


def test_expected_attention():
    assert expected_attention([]) == "routine"
    assert expected_attention([lab("LOW_ACTIVITY_DAY", sev="info")]) == "routine"
    assert expected_attention([lab(sev="review"), lab(sev="urgent-review")]) == "urgent-review"
    assert expected_attention([lab(decoy=True)]) == "routine"
