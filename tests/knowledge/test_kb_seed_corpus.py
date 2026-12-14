"""The committed seed corpus: valid manifests, guards pass, numbers match agent.toml (freshness),
and no wording the narrative guardrail forbids (passages may be quoted in reports)."""

import re

import pytest
from kb_helpers import SEED

from agent.config import load_config
from knowledge.config import load_knowledge_config
from knowledge.ingest import guards
from knowledge.ingest.loaders import load
from knowledge.models import Manifest

KCFG = load_knowledge_config()
RULES = load_config()["rules"]
MANIFESTS = {c: Manifest.load(SEED / c / "MANIFEST.toml") for c in KCFG.collections}


def docs():
    for coll, m in MANIFESTS.items():
        for d in m.documents:
            yield coll, d


def text(coll, d):
    return load(SEED / coll / d.file, d.doc_id).text


def test_manifests_match_collections_and_files_exist():
    assert set(MANIFESTS) == {"clinical_guidelines", "agent_rules", "platform_docs"}
    for coll, m in MANIFESTS.items():
        assert m.collection == coll
        listed = {d.file for d in m.documents}
        on_disk = {p.name for p in (SEED / coll).glob("*.md")}
        assert listed == on_disk, f"{coll}: unlisted or missing files"
    assert MANIFESTS["clinical_guidelines"].documents == []          # until Q1 is answered


@pytest.mark.parametrize("coll, d", list(docs()), ids=lambda x: getattr(x, "doc_id", x))
def test_seed_docs_pass_guards(coll, d):
    assert guards.check(d, text(coll, d), KCFG.collection(coll)) == []


@pytest.mark.parametrize("coll, d", list(docs()), ids=lambda x: getattr(x, "doc_id", x))
def test_no_forbidden_narrative_terms(coll, d):
    body = text(coll, d)
    for pattern in load_config()["guardrails"]["forbidden_patterns"]:
        assert not re.search(pattern, body, flags=re.I), f"{d.doc_id}: {pattern}"


C, D, Q, P = RULES["cardio"], RULES["detection"], RULES["data_quality"], RULES["physiology"]
EXPECTED = {   # each note must state the value currently in agent.toml
    "agent_rules/r-hr-rest-01.md": [f"at or above {C['high_hr_bpm']} bpm",
                                    f"at least {C['min_run_minutes']} minutes",
                                    f"at most {D['rest_max_steps_per_min']} steps per minute",
                                    f"at most {C['max_dip_minutes']} minutes",
                                    f"at least {D['exercise_min_steps_per_min']} steps per minute",
                                    f"below {D['min_window_coverage_pct']} percent"],
    "agent_rules/r-hr-low-01.md": [f"below {C['low_hr_bpm']} bpm",
                                   f"at least {C['min_run_minutes']} minutes"],
    "agent_rules/r-rhr-01.md": [f"at least {D['elevated_rhr_delta_bpm']} bpm above",
                                f"below {C['min_night_coverage_pct']} percent"],
    "agent_rules/r-sleep-01.md": [f"at least {D['min_short_night_streak']} consecutive nights",
                                  f"less than {D['short_night_hours']:g} hours"],
    "agent_rules/r-med-01.md": [f"at least {D['min_missed_dose_streak']} consecutive"],
    "agent_rules/r-act-01.md": [f"below {D['low_activity_pct_of_median']} percent",
                                f"at least {Q['good_day_coverage_pct']} percent"],
    "agent_rules/r-stress-01.md": [f"at least {P['eda_rise_us']:g} microsiemens",
                                   f"at least {P['min_eda_rise_minutes']} minutes",
                                   f"at least {D['stress_hr_above_baseline_bpm']} bpm above"],
    "agent_rules/r-dq-gap-01.md": [f"at least {Q['min_gap_minutes'] // 60} hours",
                                   f"below {Q['good_day_coverage_pct']} percent",
                                   f"fewer than {Q['usable_min_good_days']} good days"],
    "agent_rules/r-dq-art-01.md": [f"at least {Q['min_artifact_minutes']} consecutive minutes"],
    "platform_docs/resting-heart-rate.md": [f"At least {C['min_resting_minutes']} such minutes",
                                            f"at least {C['min_night_coverage_pct']} percent"],
    "platform_docs/coverage.md": [f"at least {Q['good_day_coverage_pct']} percent",
                                  f"at least {Q['usable_min_good_days']} good days"],
    "platform_docs/sleep-sessions.md": [f"at least {Q['usable_min_sleep_nights']} nights"],
}


@pytest.mark.parametrize("path, phrases", EXPECTED.items(), ids=list(EXPECTED))
def test_rule_notes_match_agent_toml(path, phrases):
    """Freshness (KB-9): if a threshold changes in agent.toml, this fails until the note is
    updated (and its manifest version bumped)."""
    body = " ".join((SEED / path).read_text().split())
    for phrase in phrases:
        assert phrase in body, f"{path}: expected '{phrase}' (from agent.toml)"
