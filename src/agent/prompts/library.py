"""Versioned prompt templates. Every LLM prompt in the project lives in ``templates/`` as a file.

File name: ``<name>.v<version>.prompt``. Format:

    ---
    name: tutorial.facts_summary
    version: 1
    description: one line on what the prompt is for
    variables: definitions, summary_format, facts_json
    ---
    <prompt body with ${variable} placeholders>

Rules (enforced by tests):
- Placeholders in the body must equal the declared ``variables``; rendering needs exactly those.
- A published version is immutable: ``templates/LOCK.json`` pins each version's SHA-256. To change a
  prompt, add ``.v<N+1>`` (and lock it); never edit an existing version.
- ``RenderedPrompt.prompt_id`` (``name@vN``) and ``template_sha256`` go into the audit log.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from functools import cache
from pathlib import Path
from string import Template

TEMPLATES_DIR = Path(__file__).parent / "templates"
LOCK_FILE = TEMPLATES_DIR / "LOCK.json"
_REQUIRED = {"name", "version", "description", "variables"}


class PromptError(ValueError):
    pass


@dataclass(frozen=True)
class RenderedPrompt:
    text: str
    prompt_id: str  # e.g. "tutorial.facts_summary@v1"
    template_sha256: str


@dataclass(frozen=True)
class PromptTemplate:
    name: str
    version: int
    description: str
    variables: tuple[str, ...]
    body: str
    path: Path

    @property
    def prompt_id(self) -> str:
        return f"{self.name}@v{self.version}"

    @property
    def sha256(self) -> str:
        return hashlib.sha256(self.path.read_bytes()).hexdigest()

    def placeholders(self) -> set[str]:
        found = set()
        for m in Template.pattern.finditer(self.body):
            if m.group("invalid") is not None:
                raise PromptError(f"{self.prompt_id}: invalid '$' at offset {m.start()}")
            name = m.group("named") or m.group("braced")
            if name:
                found.add(name)
        return found

    def render(self, **values: str) -> RenderedPrompt:
        expected = set(self.variables)
        missing, extra = expected - set(values), set(values) - expected
        if missing or extra:
            raise PromptError(
                f"{self.prompt_id}: missing {sorted(missing)}, unexpected {sorted(extra)}"
            )
        text = Template(self.body).substitute({k: str(v) for k, v in values.items()})
        return RenderedPrompt(text=text, prompt_id=self.prompt_id, template_sha256=self.sha256)


def parse_template(path: Path) -> PromptTemplate:
    raw = path.read_text()
    if not raw.startswith("---\n"):
        raise PromptError(f"{path.name}: missing '---' header")
    header, sep, body = raw[4:].partition("\n---\n")
    if not sep:
        raise PromptError(f"{path.name}: header not closed with '---'")
    meta = {}
    for line in header.splitlines():
        key, _, value = line.partition(":")
        meta[key.strip()] = value.strip()
    if _REQUIRED - set(meta):
        raise PromptError(f"{path.name}: header missing {sorted(_REQUIRED - set(meta))}")
    if body.endswith("\n"):  # files end with a newline; the prompt itself does not
        body = body[:-1]
    variables = tuple(v.strip() for v in meta["variables"].split(",") if v.strip())
    tpl = PromptTemplate(
        name=meta["name"],
        version=int(meta["version"]),
        description=meta["description"],
        variables=variables,
        body=body,
        path=path,
    )
    if path.name != f"{tpl.name}.v{tpl.version}.prompt":
        raise PromptError(f"{path.name}: file name must be {tpl.name}.v{tpl.version}.prompt")
    if tpl.placeholders() != set(variables):
        raise PromptError(
            f"{tpl.prompt_id}: placeholders {sorted(tpl.placeholders())} "
            f"!= declared variables {sorted(variables)}"
        )
    return tpl


@cache
def _library(directory: str) -> dict[tuple[str, int], PromptTemplate]:
    lib = {}
    for path in sorted(Path(directory).glob("*.prompt")):
        tpl = parse_template(path)
        lib[(tpl.name, tpl.version)] = tpl
    return lib


def get(name: str, version: int | None = None, directory: Path = TEMPLATES_DIR) -> PromptTemplate:
    """A template by name; the highest version unless ``version`` is given."""
    lib = _library(str(directory))
    versions = sorted(v for (n, v) in lib if n == name)
    if not versions:
        raise PromptError(f"no prompt template named {name!r}")
    chosen = versions[-1] if version is None else version
    if (name, chosen) not in lib:
        raise PromptError(f"{name!r} has no version {chosen} (available: {versions})")
    return lib[(name, chosen)]


def render(name: str, version: int | None = None, **values: str) -> RenderedPrompt:
    return get(name, version).render(**values)


def text(name: str, version: int | None = None, **values: str) -> str:
    """Shortcut for callers that only need the prompt text."""
    return render(name, version, **values).text


def all_templates(directory: Path = TEMPLATES_DIR) -> list[PromptTemplate]:
    return list(_library(str(directory)).values())


def lock_entries(directory: Path = TEMPLATES_DIR) -> dict[str, str]:
    return {t.prompt_id: t.sha256 for t in all_templates(directory)}


def write_lock(directory: Path = TEMPLATES_DIR) -> None:
    """Record the SHA-256 of every version (run after *adding* a new version)."""
    (directory / "LOCK.json").write_text(
        json.dumps(lock_entries(directory), indent=2, sort_keys=True) + "\n"
    )
