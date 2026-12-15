# Prompts

`library.py` loads versioned templates from `templates/` (`<name>.v<N>.prompt`), checked against `templates/LOCK.json` (SHA-256). Callers pin versions: P1 uses `write_narrative@v1`, P2 uses `@v2`. Templates are never edited in place: add a new version and run `write_lock()`.
