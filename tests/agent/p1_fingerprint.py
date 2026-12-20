"""Fingerprints of Prototype-1 reports, so P2 work can prove P1 is unchanged (``--mode p1``).

``data/p1_fingerprints.json`` was recorded on 2026-12-14 from the code at release v0.1-prototype1
+ knowledge ingestion (before any P2 graph change). Re-recorded on 2026-12-20 for v1.0, when the
report's ``provenance.agent_version`` became 1.0.0 and was excluded from the fingerprint (a release
label, not report content). Before re-recording it was checked that the old method still matched
the 2026-12-14 hashes, and that the new method gives the same hashes for 0.1.0 and 1.0.0.
Regenerate ONLY for a deliberate P1 change:
    python tests/agent/p1_fingerprint.py --write
"""

from __future__ import annotations

import hashlib
import json
import sys
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DATA = Path(__file__).with_name("data") / "p1_fingerprints.json"
S, E = datetime(2026, 3, 2, tzinfo=UTC), datetime(2026, 3, 9, tzinfo=UTC)
PATIENTS = [f"SYN-{i:04d}" for i in range(1, 11)]


def normalized(report: dict) -> str:
    r = json.loads(json.dumps(report, default=str))
    r.pop("generated_at_utc", None)                      # wall clock
    r.get("provenance", {}).pop("agent_version", None)  # release label, not report content
    return json.dumps(r, sort_keys=True)


def fingerprints(client, mode: str | None = None) -> dict[str, dict[str, str]]:
    from agent.audit import AuditLog
    from agent.graph import RunContext, run_week
    from agent.llm import MockLLM
    from agent.rules import load_rules
    from agent.state import AgentState, RunConfig
    from agent.tools import build_restricted_registry
    from sandbox.simulated_llm import simulated_agent_llm

    out: dict[str, dict[str, str]] = {}
    for label, make_llm in (("llm_off", lambda: None),
                            ("mock_llm", lambda: MockLLM(simulated_agent_llm))):
        out[label] = {}
        for pid in PATIENTS:
            llm = make_llm()
            audit = AuditLog(None, run_id="fp")
            kwargs = {} if mode is None else {"mode": mode}
            ctx = RunContext(registry=build_restricted_registry(client, audit=audit), audit=audit,
                             rules=load_rules(), llm=llm, run_dir=None, **kwargs)
            cfg = RunConfig(run_id="fp", patient_id=pid, window_start=S, window_end=E,
                            llm_enabled=llm is not None)
            st = run_week(AgentState(config=cfg), ctx)
            out[label][pid] = hashlib.sha256(normalized(st.report).encode()).hexdigest()
    return out


if __name__ == "__main__" and "--write" in sys.argv:
    import tempfile

    sys.path[:0] = [str(ROOT / "src"), str(ROOT)]
    from agent.tools.technohealth import LocalTechnohealthClient
    from sandbox.generator import generate_cohort

    with tempfile.TemporaryDirectory() as tmp:
        generate_cohort(ROOT / "sandbox" / "cohorts" / "default.json", tmp, with_history=False)
        fp = fingerprints(LocalTechnohealthClient(tmp))
    DATA.parent.mkdir(exist_ok=True)
    DATA.write_text(json.dumps(fp, indent=2, sort_keys=True) + "\n")
    print(f"wrote {DATA}")
