"""Demo: an agent run asks the tools gateway for data; the policy allows some calls, denies others.

    python tutorials/04_aws_patterns/01_policy_gateway/run_policy_gateway.py [--audit audit.jsonl]

Offline, synthetic data only. No LLM is needed: the calls an LLM would request are scripted, so
the point is what the GATEWAY does with them.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path[:0] = [str(Path(__file__).resolve().parents[3] / "src"),
                str(Path(__file__).resolve().parents[3])]

from policy_gateway import Policy, Principal, ToolsGateway, make_tools  # noqa: E402

from sandbox.synthetic_hr import Event, WeekSpec, generate_week  # noqa: E402

STORE = {
    "SYN-T01": generate_week(WeekSpec(seed=1, events=(Event("high_hr", 2, 10, 40, 150),))),
    "SYN-T02": generate_week(WeekSpec(seed=2)),
}

# What an agent run for SYN-T01 asks for, in order (as an LLM in `investigate` might).
SCRIPT = [
    ("load_patient_week", "get_week_stats", {"patient_id": "SYN-T01"}),
    ("investigate", "get_hr_window",
     {"patient_id": "SYN-T01", "start": "2026-03-04T09:30", "end": "2026-03-04T11:00"}),
    ("investigate", "get_hr_window",                      # another patient: out of scope
     {"patient_id": "SYN-T02", "start": "2026-03-04T09:30", "end": "2026-03-04T11:00"}),
    ("investigate", "get_week_stats", {"patient_id": "SYN-T01"}),   # not granted to this node
    ("investigate", "get_hr_window",                      # whole day: window too large
     {"patient_id": "SYN-T01", "start": "2026-03-04T00:00", "end": "2026-03-05T00:00"}),
    ("investigate", "get_hr_window",                      # budget of 3 already used
     {"patient_id": "SYN-T01", "start": "2026-03-04T10:00", "end": "2026-03-04T10:30"}),
    ("investigate", "delete_patient", {"patient_id": "SYN-T01"}),   # no such tool
]


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--audit", type=Path, help="also append audit records to this JSONL file")
    args = ap.parse_args(argv)

    gateway = ToolsGateway(Policy.load(), make_tools(STORE), audit_path=args.audit)
    print("Tools visible to node 'investigate':",
          [t["name"] for t in gateway.list_tools(
              Principal("weekly-summary-agent", "investigate", "run-1", "SYN-T01"))])
    print()
    print(f"{'node':<18} {'tool':<15} {'decision':<6} {'code':<17} reason")
    for node, tool, tool_args in SCRIPT:
        p = Principal("weekly-summary-agent", node, "run-1", "SYN-T01", on_behalf_of="dr.demo")
        r = gateway.call(p, tool, tool_args)
        extra = ""
        if r.data:
            extra = f"  [redacted serial: {'device_serial' not in r.data}"
            extra += f", rows: {len(r.data['rows'])}]" if "rows" in r.data else "]"
        decision = "allow" if r.ok else "deny"
        print(f"{node:<18} {tool:<15} {decision:<6} {r.code:<17} {r.reason}{extra}")

    intruder = Principal("unregistered-agent", "investigate", "run-2", "SYN-T01")
    r = gateway.call(intruder, "get_hr_window", SCRIPT[1][2])
    print(f"{'(other agent)':<18} {'get_hr_window':<15} {'deny':<6} {r.code:<17} {r.reason}")
    print(f"\n{len(gateway.audit)} audit records written"
          + (f" to {args.audit}" if args.audit else " (in memory)"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
