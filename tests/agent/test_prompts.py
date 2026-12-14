"""Versioned prompt templates: format, rendering, immutability, and no inline prompts."""

import json
import re
from pathlib import Path

import pytest

from agent.prompts import library as prompts
from agent.prompts.library import PromptError, parse_template

ROOT = Path(__file__).resolve().parents[2]


def test_every_template_parses_and_declares_exactly_its_placeholders():
    templates = prompts.all_templates()
    assert len(templates) >= 9
    for t in templates:
        assert t.description and t.version >= 1
        assert t.placeholders() == set(t.variables)


def test_published_versions_are_locked_and_unchanged():
    """Editing an existing version is forbidden: add .v<N+1> and re-lock instead."""
    lock = json.loads(prompts.LOCK_FILE.read_text())
    current = prompts.lock_entries()
    assert set(current) == set(lock), "new or removed template: run write_lock() after review"
    changed = [pid for pid, sha in current.items() if lock[pid] != sha]
    assert not changed, f"published prompt versions were edited: {changed}"


def test_render_requires_exact_variables():
    t = prompts.get("tutorial.revise", version=1)
    with pytest.raises(PromptError, match="missing"):
        t.render(summary_format="x", draft="y")
    with pytest.raises(PromptError, match="unexpected"):
        t.render(summary_format="x", draft="y", feedback="z", extra="!")
    out = t.render(summary_format="FMT", draft="D", feedback="F")
    assert out.prompt_id == "tutorial.revise@v1" and len(out.template_sha256) == 64
    assert out.text.startswith("TASK: revise\n") and "<feedback>\nF\n</feedback>" in out.text


def test_values_are_not_reinterpreted_as_placeholders():
    out = prompts.text("tutorial.source_csv", version=1, data_csv="price: $5 ${not_a_var}")
    assert "$5 ${not_a_var}" in out


def test_latest_version_is_default(tmp_path):
    for v, body in ((1, "one ${x}"), (2, "two ${x}")):
        (tmp_path / f"demo.v{v}.prompt").write_text(
            f"---\nname: demo\nversion: {v}\ndescription: d\nvariables: x\n---\n{body}\n")
    assert prompts.get("demo", directory=tmp_path).render(x="!").text == "two !"
    assert prompts.get("demo", version=1, directory=tmp_path).render(x="!").text == "one !"


@pytest.mark.parametrize("content,error", [
    ("no header", "missing '---'"),
    ("---\nname: bad\nversion: 1\ndescription: d\nvariables:\n---\nuses ${y}\n", "placeholders"),
    ("---\nname: other\nversion: 1\ndescription: d\nvariables:\n---\nx\n", "file name"),
    ("---\nname: bad\nversion: 1\nvariables:\n---\nx\n", "header missing"),
])
def test_malformed_templates_are_rejected(tmp_path, content, error):
    path = tmp_path / "bad.v1.prompt"
    path.write_text(content)
    with pytest.raises(PromptError, match=error):
        parse_template(path)


def test_no_inline_llm_prompts_in_code():
    """Prompt text lives in templates: no 'TASK:' prompt headers or tagged blocks in .py files."""
    pattern = re.compile(r"""["']TASK: |["']<(data_csv|facts_json|draft|feedback)>""")
    offenders = []
    for path in [*ROOT.glob("src/**/*.py"), *ROOT.glob("tutorials/**/*.py")]:
        if path.name.startswith("test_"):  # tests may script fake LLM replies
            continue
        if pattern.search(path.read_text()):
            offenders.append(str(path.relative_to(ROOT)))
    assert offenders == []
