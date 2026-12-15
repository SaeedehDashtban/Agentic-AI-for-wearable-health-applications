# Prompt templates

Versioned prompts `<name>.v<N>.prompt`. A header declares name, version, description and variables; the body uses `${variable}`. `LOCK.json` holds the SHA-256 of every version, and a test fails if a locked template is edited. To change a prompt, add a new version and run `python -c "from agent.prompts import library; library.write_lock()"`.

- `agent.*`: the agent (P1 uses v1; P2 adds `write_narrative`/`revise_narrative` v2).
- `tutorial.*`: M1/M2 tutorials.
