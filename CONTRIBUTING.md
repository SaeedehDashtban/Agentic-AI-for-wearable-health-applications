# Contributing

Thanks for your interest. This is a research prototype built during a 12-week supervised project. Issues and pull requests are welcome, especially bug reports, test cases and documentation fixes.

## Ground rules (non-negotiable)

1. **Synthetic data only.** Never add real or identifiable patient data, in code, tests, fixtures, issues or screenshots. Use the generator (`sandbox/generator/`) or hand-written synthetic fixtures.
2. **Supports clinicians, never diagnoses or prescribes.** Every report carries the disclaimer and stops at the human-review step. Changes that weaken either will not be merged.
3. **Least-privilege tools.** Tools are read-only, allowlisted per node, and have typed input and output schemas. No tool writes to the data platform.
4. **No secrets in git.** Keys live in `.env` (see `.env.example`), which is gitignored.
5. **Tests run offline.** Every LLM call goes through `src/agent/llm.py` and can be mocked. A test must never call a real model or need network access.
6. **Respect licences.** Do not commit copyrighted papers or guideline texts you may not redistribute. Do not copy course lab solutions (DeepLearning.AI / Coursera honor code); reimplement ideas on this use case.

## Set up

```bash
python3 -m venv .venv && source .venv/bin/activate     # Python >= 3.11
pip install -r requirements.txt && pip install -e .
python -m sandbox.generator --cohort sandbox/cohorts/default.json   # synthetic cohort (gitignored)
bash scripts/demo.sh --setup --no-pause --no-open                    # smoke test: index, history, P1 + P2 runs
```

## Before you open a pull request

```bash
ruff check .            # lint (config in pyproject.toml)
pytest                  # full offline suite; CI runs the same two commands
pytest -m integration   # optional: against `docker compose up -d` (mock API, vectordb)
```

- **Add tests** for every change in behaviour (`tests/` mirrors `src/`).
- **Keep P1 stable.** `tests/agent/p1_fingerprint.py` proves that Prototype 1 reports are unchanged. If you change P1 output on purpose, regenerate them (`python tests/agent/p1_fingerprint.py --write`) and explain why in the PR.
- **Record decisions.** A design decision someone may later ask "why?" about gets a short ADR in `docs/decisions/` (copy the format of an existing one, next free number).
- **Configuration, not constants.** Thresholds, limits and model names belong in `src/agent/agent.toml`, never in code.
- **Prompts are versioned.** Change a prompt by adding a new `*.vN.prompt` file and updating `LOCK.json`; don't edit a locked version.
- **Knowledge-base sources** must be listed in their collection's `MANIFEST.toml` with a licence and classification; changed files need a version bump. Re-run `python -m knowledge.ingest --all`.

## Commit messages

Short imperative subject with a scope prefix, as in the history: `feat(knowledge): …`, `fix(agent): …`, `eval(p2): …`, `docs: …`, `test: …`. Add an entry under **Unreleased** in [CHANGELOG.md](CHANGELOG.md).

## Reporting a problem

Open an issue with the command you ran, the output, and the run folder's `trace/trace.md` if relevant (it holds no secrets, and the data is synthetic). For a security issue, please do not open a public issue; contact the maintainer through GitHub instead.
