# CI workflow

`ci.yml`: on every push and pull request, installs `requirements.txt` on Python 3.11, then runs `ruff check .` and `pytest`. The tests are offline: no Gemini call, no Docker, no model download.
