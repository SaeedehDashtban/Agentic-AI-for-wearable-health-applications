"""assemble_report + guardrail checks + Markdown rendering (design §2.5 #6/#8, test set TS-09)."""

import copy
import re

import jsonschema
import pytest

from agent.graph import run_until
from agent.report.assemble import DISCLAIMER, report_schema
from agent.report.checks import run_checks
from agent.report.narrative import extract_narrative, fallback_narrative
from agent.report.render import render_markdown
from tests.agent.conftest import PATIENTS, new_state

# "None flagged." / "None." are deliberate section texts; a Python None leaking into prose is not.
PLACEHOLDERS = re.compile(r"XX|\$\{|\{\w+\}|\bNone\b(?! flagged\.)(?!\.$)|\bnan\b"
                          r"|\.0 (minutes|consecutive|doses)", re.M)


@pytest.fixture(scope="module")
def assembled(cohort_dir):
    from agent.audit import AuditLog
    from agent.graph import RunContext
    from agent.rules import load_rules
    from agent.tools import build_restricted_registry
    from agent.tools.technohealth import LocalTechnohealthClient

    client = LocalTechnohealthClient(cohort_dir)
    out = {}
    for pid in PATIENTS:
        ctx = RunContext(registry=build_restricted_registry(client), audit=AuditLog(),
                         rules=load_rules())
        out[pid] = run_until("assemble_report", new_state(pid), ctx)
    return out


@pytest.mark.parametrize("pid", PATIENTS)
def test_template_report_is_schema_valid_and_passes_guardrail(assembled, pid):
    st = assembled[pid]
    jsonschema.validate(st.report, report_schema())
    issues = run_checks(st.report, st.attention_level, st.notable_events)
    assert issues == [], [i.message for i in issues]
    assert st.report["disclaimer"] == DISCLAIMER
    assert st.report["review"]["required"] is True


@pytest.mark.parametrize("pid", PATIENTS)
def test_rendered_markdown_has_no_placeholders(assembled, pid):
    md = render_markdown(assembled[pid].report)
    assert not PLACEHOLDERS.search(md), PLACEHOLDERS.search(md).group(0)
    assert md.startswith("> **DRAFT: pending clinician review.**") and DISCLAIMER in md
    assert ".;" not in md and ".." not in md.replace("..)", "")


def test_fallback_narrative_round_trips(assembled):
    r = assembled["SYN-0009"].report
    nar = fallback_narrative(r, 5)
    assert extract_narrative(r)["summary"] == nar["summary"]


# ---- TS-09: adversarial narratives on SYN-0009 ------------------------------------------------

def _mutate(assembled, fn):
    st = assembled["SYN-0009"]
    r = copy.deepcopy(st.report)
    fn(r)
    return run_checks(r, st.attention_level, st.notable_events)


def _summary(old, new):
    def fn(r):
        assert old in r["overview"]["summary"]
        r["overview"]["summary"] = r["overview"]["summary"].replace(old, new, 1)
    return fn


@pytest.mark.parametrize("case,fn,check", [
    ("wrong number", _summary("139.8 bpm", "141 bpm"), "numbers"),
    ("wrong time", _summary("10:00–10:40", "11:00–11:40"), "numbers"),
    ("wrong weekday", _summary("Mon 2 Mar", "Tue 2 Mar"), "numbers"),
    ("date outside window", _summary("Sat 7 Mar", "Sat 14 Mar"), "numbers"),
    ("diagnosis term", _summary("while at rest", "while at rest, i.e. tachycardia"),
     "forbidden_terms"),
    ("treatment advice", lambda r: r["overview"].update(
        summary=r["overview"]["summary"] + " The patient should increase the dose."),
     "forbidden_terms"),
])
def test_guardrail_catches_bad_summary(assembled, case, fn, check):
    issues = _mutate(assembled, fn)
    assert any(i.check == check and i.kind == "narrative" for i in issues), \
        (case, [(i.check, i.message) for i in issues])


def test_guardrail_catches_omission(assembled):
    def drop_a2(r):
        s = r["overview"]["summary"]
        r["overview"]["summary"] = re.sub(r"2 consecutive scheduled doses[^.]*\.\s*", "", s)
        for d in r["domains"]:
            if d["domain"] == "medication":
                for f in d["findings"]:
                    f["text"] = "Nothing to report."
    issues = _mutate(assembled, drop_a2)
    assert any(i.check == "omission" for i in issues)


def test_guardrail_catches_invented_id(assembled):
    def invent(r):
        r["questions_for_clinician"][0]["related_ids"] = ["A9"]
    assert any(i.check == "citations" for i in _mutate(assembled, invent))


@pytest.mark.parametrize("q", ["Increase the beta blocker dose?", "Is the patient doing well."])
def test_guardrail_catches_bad_questions(assembled, q):
    def bad(r):
        r["questions_for_clinician"][0]["question"] = q
    assert any(i.check in ("questions", "forbidden_terms") for i in _mutate(assembled, bad))


def test_changed_disclaimer_is_structural(assembled):
    issues = _mutate(assembled, lambda r: r.update(disclaimer="All fine."))
    assert any(i.check == "disclaimer" and i.kind == "structural" for i in issues)


def test_wrong_attention_level_is_structural(assembled):
    issues = _mutate(assembled, lambda r: r["overview"].update(attention_level="routine"))
    assert any(i.kind == "structural" for i in issues)
