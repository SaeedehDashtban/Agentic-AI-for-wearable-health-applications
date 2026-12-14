"""CLI: python -m sandbox.generator --cohort sandbox/cohorts/default.json [--out DIR]"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from sandbox.generator.core import generate_cohort


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate a synthetic cohort (no real data).")
    parser.add_argument("--cohort", default="sandbox/cohorts/default.json")
    parser.add_argument("--out", help="output dir (default: data/synthetic/<cohort name>)")
    parser.add_argument("--no-history", action="store_true",
                        help="skip the cohort's prior weeks (history section)")
    args = parser.parse_args()
    name = json.loads(Path(args.cohort).read_text())["cohort"]
    out = Path(args.out or f"data/synthetic/{name}")
    manifest = generate_cohort(args.cohort, out, with_history=not args.no_history)
    history = f" + {manifest.history_weeks} prior weeks" if manifest.history_weeks else ""
    print(
        f"Generated cohort '{manifest.cohort}': {len(manifest.patients)} patients x "
        f"{manifest.days} days{history} -> {out}  (self-check passed)"
    )


if __name__ == "__main__":
    main()
