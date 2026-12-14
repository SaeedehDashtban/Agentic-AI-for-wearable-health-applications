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
    args = parser.parse_args()
    name = json.loads(Path(args.cohort).read_text())["cohort"]
    out = Path(args.out or f"data/synthetic/{name}")
    manifest = generate_cohort(args.cohort, out)
    print(
        f"Generated cohort '{manifest.cohort}': {len(manifest.patients)} patients x "
        f"{manifest.days} days -> {out}  (self-check passed)"
    )


if __name__ == "__main__":
    main()
