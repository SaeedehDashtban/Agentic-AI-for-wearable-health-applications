"""Pattern 1: a policy-enforcing tools gateway with request/response interceptors.

AWS guidance (Governing and architecting the diversity of agentic AI at scale):
  - tools gateway pattern: "a centralized gateway service manages tool discovery, security,
    versioning, and invocation. Agents dispatch requests to the gateway" (p. 30);
  - access control: "permission boundaries for agent actions and tool access, audit trails of
    agent decisions and actions" (p. 25);
  - AgentCore Gateway Interceptors "evaluate, filter, manipulate and block" tool calls and
    responses; AgentCore Policy gives fine-grained authorization (p. 25).

Here, on our health use case: an agent asks for heart-rate data through ONE gateway. Every call
passes, in order:
  1. tool exists                         -> UNKNOWN_TOOL
  2. principal is the registered agent   -> NOT_PERMITTED
  3. node is granted the tool            -> NOT_PERMITTED
  4. node budget not exhausted           -> BUDGET_EXHAUSTED
  5. request interceptor: args schema    -> INVALID_ARGS
  6. request interceptor: scope          -> OUT_OF_SCOPE
  7. tool runs (read-only)
  8. response interceptor: redact + truncate
and every decision, allow or deny, is written to the audit log with its reason.
Default is deny: anything the policy does not grant is refused.
"""

from __future__ import annotations

import json
import time
import tomllib
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from agent.tools.hr_stats import build_facts

POLICY_PATH = Path(__file__).with_name("policy.toml")


# ---------- identity ----------

@dataclass(frozen=True)
class Principal:
    """Who is calling. Asserted, not authenticated (ADR 0016)."""

    agent_id: str
    node: str
    run_id: str
    patient_id: str          # the patient this run was started for
    on_behalf_of: str = "unknown"


# ---------- policy ----------

class Grant(BaseModel):
    node: str
    tools: list[str]
    budget: int = Field(ge=0)


class Policy(BaseModel):
    model_config = ConfigDict(extra="forbid")
    agent: dict[str, str]
    grants: list[Grant]
    scope: dict[str, Any]
    output: dict[str, Any]

    @classmethod
    def load(cls, path: Path = POLICY_PATH) -> Policy:
        return cls.model_validate(tomllib.loads(path.read_text()))

    def grant_for(self, node: str) -> Grant | None:
        return next((g for g in self.grants if g.node == node), None)


# ---------- tools (read-only) and their argument schemas ----------

class WeekStatsArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    patient_id: str


class HrWindowArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    patient_id: str
    start: datetime
    end: datetime


@dataclass
class Tool:
    name: str
    description: str
    args_model: type[BaseModel]
    fn: Callable[[BaseModel], dict]


def make_tools(store: dict[str, list[dict]]) -> dict[str, Tool]:
    """Two read-only tools over an in-memory store of synthetic patients."""

    def get_week_stats(a: WeekStatsArgs) -> dict:
        facts = build_facts(store[a.patient_id])
        return {"patient_id": a.patient_id, "device_serial": "SN-SYNTH-0001", **facts}

    def get_hr_window(a: HrWindowArgs) -> dict:
        lo, hi = a.start.strftime("%Y-%m-%dT%H:%M"), a.end.strftime("%Y-%m-%dT%H:%M")
        rows = [r for r in store[a.patient_id] if lo <= r["timestamp"] < hi]
        return {"patient_id": a.patient_id, "device_serial": "SN-SYNTH-0001", "rows": rows}

    return {
        "get_week_stats": Tool("get_week_stats", "Weekly heart-rate statistics and flags.",
                               WeekStatsArgs, get_week_stats),
        "get_hr_window": Tool("get_hr_window", "Heart-rate rows in a time window (max 4 h).",
                              HrWindowArgs, get_hr_window),
    }


# ---------- gateway ----------

@dataclass
class GatewayResult:
    ok: bool
    code: str                    # "OK" or an error code
    reason: str
    data: dict | None = None


@dataclass
class ToolsGateway:
    policy: Policy
    tools: dict[str, Tool]
    audit_path: Path | None = None
    audit: list[dict] = field(default_factory=list)
    _used: dict[tuple[str, str], int] = field(default_factory=dict)   # (run_id, node) -> calls

    # -- discovery: an agent sees only the tools its node is granted --
    def list_tools(self, principal: Principal) -> list[dict]:
        grant = self.policy.grant_for(principal.node)
        registered = principal.agent_id == self.policy.agent["agent_id"]
        allowed = set(grant.tools) if grant and registered else set()
        return [{"name": t.name, "description": t.description,
                 "input_schema": t.args_model.model_json_schema()}
                for t in self.tools.values() if t.name in allowed]

    def call(self, principal: Principal, tool_name: str, args: dict) -> GatewayResult:
        started = time.perf_counter()
        result = self._decide_and_run(principal, tool_name, args)
        self._write_audit(principal, tool_name, args, result, started)
        return result

    # -- the ordered checks --
    def _decide_and_run(self, p: Principal, tool_name: str, args: dict) -> GatewayResult:
        tool = self.tools.get(tool_name)
        if tool is None:
            return GatewayResult(False, "UNKNOWN_TOOL", f"no tool named {tool_name!r}")
        if p.agent_id != self.policy.agent["agent_id"]:
            return GatewayResult(False, "NOT_PERMITTED", f"agent {p.agent_id!r} is not registered")
        grant = self.policy.grant_for(p.node)
        if grant is None or tool_name not in grant.tools:
            return GatewayResult(False, "NOT_PERMITTED",
                                 f"node {p.node!r} is not granted {tool_name!r} (default deny)")
        key = (p.run_id, p.node)
        if self._used.get(key, 0) >= grant.budget:
            return GatewayResult(False, "BUDGET_EXHAUSTED",
                                 f"node {p.node!r} used its budget of {grant.budget}")
        self._used[key] = self._used.get(key, 0) + 1  # a refused-by-scope call still costs budget

        parsed, error = self._request_interceptor(p, tool, args)
        if error:
            return error
        data = tool.fn(parsed)
        return GatewayResult(True, "OK", "allowed by policy", self._response_interceptor(data))

    def _request_interceptor(self, p: Principal, tool: Tool, args: dict):
        try:
            parsed = tool.args_model.model_validate(args)
        except ValidationError as exc:
            first = exc.errors()[0]
            return None, GatewayResult(False, "INVALID_ARGS",
                                       f"{'.'.join(map(str, first['loc']))}: {first['msg']}")
        scope = self.policy.scope
        if scope.get("same_patient_only") and parsed.patient_id != p.patient_id:
            return None, GatewayResult(False, "OUT_OF_SCOPE",
                                       "run may only read its own patient")
        if isinstance(parsed, HrWindowArgs):
            minutes = (parsed.end - parsed.start).total_seconds() / 60
            if not 0 < minutes <= scope["max_window_minutes"]:
                return None, GatewayResult(
                    False, "OUT_OF_SCOPE",
                    f"window of {minutes:.0f} min is outside 1..{scope['max_window_minutes']} min")
        return parsed, None

    def _response_interceptor(self, data: dict) -> dict:
        out = {k: v for k, v in data.items() if k not in self.policy.output["redact_fields"]}
        if "rows" in out and len(out["rows"]) > self.policy.output["max_rows"]:
            out["rows"] = out["rows"][: self.policy.output["max_rows"]]
            out["truncated"] = True
        return out

    def _write_audit(self, p: Principal, tool_name: str, args: dict, r: GatewayResult,
                     started: float) -> None:
        # The audit records WHO asked for WHAT and the DECISION -- never the returned data.
        record = {
            "ts": datetime.now().astimezone().isoformat(timespec="seconds"),
            "principal": {"agent_id": p.agent_id, "node": p.node, "run_id": p.run_id,
                          "on_behalf_of": p.on_behalf_of},
            "tool": tool_name,
            "args": {k: str(v) for k, v in args.items()},
            "decision": "allow" if r.ok else "deny",
            "code": r.code,
            "reason": r.reason,
            "result_size": len(json.dumps(r.data)) if r.data else 0,
            "duration_ms": round((time.perf_counter() - started) * 1000, 2),
        }
        self.audit.append(record)
        if self.audit_path:
            with self.audit_path.open("a") as f:
                f.write(json.dumps(record) + "\n")
