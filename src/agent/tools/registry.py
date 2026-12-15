"""ToolRegistry: the single gate every tool call goes through (design §3, CLAUDE.md rule 3).

Per call it enforces, in order:
  1. the tool exists                          -> UNKNOWN_TOOL
  2. the calling node is granted the tool     -> NOT_PERMITTED   (explicit allowlist per node)
  3. the node's call budget is not exhausted  -> BUDGET_EXHAUSTED
  4. the arguments validate (Pydantic)        -> INVALID_ARGS
  5. the tool runs; client errors are mapped  -> NOT_FOUND / UNAUTHORIZED / OUT_OF_SCOPE /
                                                 UNAVAILABLE
  6. the output has the declared type
and writes one audit record per call (tool, args, status, duration, result size).

Only read-only tools can be registered. Returned patient data is never logged, at any level.
"""

from __future__ import annotations

import json
import logging
import time
from collections.abc import Iterable, Mapping

from pydantic import BaseModel, ValidationError

from agent import config
from agent.audit import AuditLog
from agent.tools.base import Tool, ToolCallRecord, ToolContext, ToolResult, WeekCache
from agent.tools.data_tools import DATA_TOOLS
from agent.tools.investigation_tools import INVESTIGATION_TOOLS
from agent.tools.knowledge_tools import KNOWLEDGE_TOOLS
from agent.tools.models import ToolError, ToolErrorCode
from agent.tools.technohealth import TechnohealthError

log = logging.getLogger("agent.tools")

# Design §3.7: which node may call which tool (prototype-1 restricted set).
DEFAULT_GRANTS: dict[str, frozenset[str]] = {
    "load_patient_week": frozenset(
        {
            "get_patient_profile",
            "get_daily_summary",
            "get_coverage",
            "get_sleep_sessions",
            "get_medications",
            "get_observations",
        }
    ),
    "investigate": frozenset({"get_signal_window"}),
    # P2 (ADR 0021): retrieval is called by CODE nodes only; the LLM never gets these tools.
    "retrieve_context": frozenset({"search_guidelines", "get_patient_history"}),
    "relate_findings": frozenset({"search_guidelines", "get_patient_history"}),
}

_HTTP_TO_CODE = {
    400: ToolErrorCode.OUT_OF_SCOPE,
    401: ToolErrorCode.UNAUTHORIZED,
    404: ToolErrorCode.NOT_FOUND,
    422: ToolErrorCode.INVALID_ARGS,
}


def _map_client_error(exc: TechnohealthError) -> ToolError:
    if exc.retryable or exc.status_code is None:
        return ToolError(ToolErrorCode.UNAVAILABLE, str(exc), retryable=True)
    code = _HTTP_TO_CODE.get(exc.status_code, ToolErrorCode.INTERNAL_ERROR)
    return ToolError(code, str(exc))


def _size(output: BaseModel) -> tuple[int | None, int]:
    """(number of records, JSON bytes): sizes only, never the content."""
    items = None
    for name in ("items", "doses", "coverage"):
        value = getattr(output, name, None)
        if isinstance(value, list):
            items = len(value)
            break
    if items is None and hasattr(output, "n"):
        items = output.n
    return items, len(output.model_dump_json())


def _safe_args(args: Mapping) -> dict:
    """Arguments are identifiers, time windows and modality names (no patient data), but we
    still keep only JSON-safe scalars and cap their length."""
    out = {}
    for k, v in args.items():
        s = v.isoformat() if hasattr(v, "isoformat") else v
        out[k] = s if isinstance(s, int | float | bool) or s is None else str(s)[:80]
    return out


class ToolRegistry:
    def __init__(
        self,
        client,
        audit: AuditLog | None = None,
        grants: Mapping[str, Iterable[str]] | None = None,
        budgets: Mapping[str, int] | None = None,
        tools: Iterable[Tool] | None = None,
    ):
        self.client = client
        self.audit = audit or AuditLog()
        self.grants = {
            node: frozenset(names) for node, names in (grants or DEFAULT_GRANTS).items()
        }
        self.budgets = dict(config.TOOL_CALL_BUDGETS if budgets is None else budgets)
        self.week: WeekCache | None = None
        self.knowledge = None  # KnowledgeServices, set by the runner in P2
        self.requested_by_user: str | None = None  # --requested-by (asserted, ADR 0016)
        from agent.tracing import NullTracer

        self.tracer = NullTracer()  # replaced by run_week with the run's tracer
        self.records: list[ToolCallRecord] = []
        self._tools: dict[str, Tool] = {}
        self._calls_per_node: dict[str, int] = {}
        self._seq = 0
        for tool in tools if tools is not None else [*DATA_TOOLS, *INVESTIGATION_TOOLS,
                                                       *KNOWLEDGE_TOOLS]:
            self.register(tool)
        unknown = {n for names in self.grants.values() for n in names} - set(self._tools)
        if unknown:
            raise ValueError(f"grants reference unregistered tools: {sorted(unknown)}")

    # -- registration and introspection --
    def register(self, tool: Tool) -> None:
        if not tool.read_only:
            raise ValueError(f"{tool.name}: only read-only tools may be registered (rule 3)")
        if tool.name in self._tools:
            raise ValueError(f"duplicate tool {tool.name}")
        self._tools[tool.name] = tool

    def granted(self, node: str) -> list[str]:
        return sorted(self.grants.get(node, frozenset()))

    def llm_specs(self, node: str) -> list[dict]:
        """Tool specs to put in an LLM prompt: only the tools this node is granted."""
        return [self._tools[n].llm_spec() for n in self.granted(node)]

    # -- the gate --
    def call(
        self, node: str, tool_name: str, args: Mapping | BaseModel, requested_by: str = "code"
    ) -> ToolResult:
        """Run one tool call through the gate, inside a trace span. Knowledge tools also write a
        ``retrieval`` audit event: who asked, what, which collection, and what came back."""
        raw_args = args.model_dump() if isinstance(args, BaseModel) else dict(args)
        tool = self._tools.get(tool_name)
        knowledge = tool is not None and tool.kind == "knowledge"
        with self.tracer.span(f"tool:{tool_name}", **{"tool.name": tool_name,
                                                       "tool.node": node,
                                                       "tool.requested_by": requested_by}) as span:
            try:
                result = self._call(node, tool_name, raw_args, requested_by)
            except ToolError as err:
                rec = getattr(err, "record", None)
                span.set(**{"tool.call_id": rec.id if rec else None,
                            "tool.status": rec.status if rec else "error",
                            "tool.error_code": err.code.value})
                span.error(err.code.value)
                if knowledge:
                    self._audit_retrieval(node, tool_name, raw_args, requested_by, rec, None,
                                          error=f"{err.code.value}: {str(err)[:200]}")
                raise
            rec = result.record
            span.set(**{"tool.call_id": rec.id, "tool.status": rec.status,
                        "tool.duration_ms": rec.duration_ms, "tool.items": rec.result_items,
                        "tool.bytes": rec.result_bytes})
            if knowledge:
                items = list(result.output.items)
                span.set(**{"retrieval.collections": sorted({self._collection_of(tool_name, i)
                                                             for i in items}),
                            "retrieval.ids": [i.ref_id for i in items],
                            "retrieval.scores": [float(i.score) for i in items],
                            "retrieval.query": str(raw_args.get("query", ""))[:200]})
                self._audit_retrieval(node, tool_name, raw_args, requested_by, rec, items)
            return result

    def _collection_of(self, tool_name: str, item) -> str:
        if tool_name == "get_patient_history":
            return f"patient_history__{self.week.patient_id}" if self.week else "patient_history"
        return getattr(item, "collection", "")

    def _audit_retrieval(self, node, tool_name, raw_args, requested_by, rec, items, error=None):
        """One ``retrieval`` event per knowledge-tool call (who / what / which / result).
        The query text is built by code from anomaly types and rule ids (no patient values);
        returned passages are never logged, only their ids and scores."""
        from agent.report.assemble import AGENT_VERSION

        if tool_name == "get_patient_history":
            pid = self.week.patient_id if self.week else None
            collections = [f"patient_history__{pid}"] if pid else []
            scope = {"patient_id": pid,
                     "before_week": f"{self.week.start_utc:%G-W%V}" if self.week else None}
        else:
            collections = list(raw_args.get("collections") or
                               ["clinical_guidelines", "agent_rules", "platform_docs"])
            scope = None
        self.audit.write(
            "retrieval",
            who={"run_id": self.audit.run_id, "agent_version": AGENT_VERSION, "node": node,
                 "requested_by": requested_by, "on_behalf_of": self.requested_by_user},
            what={"tool": tool_name, "call_id": rec.id if rec else None,
                  "query": str(raw_args.get("query", ""))[:200], "k": raw_args.get("k"),
                  "rule_id": raw_args.get("rule_id"),
                  "record_types": raw_args.get("record_types")},
            collections=collections, scope=scope,
            status="ok" if error is None else "refused",
            error=error,
            results=[{"id": i.ref_id, "score": round(float(i.score), 4)} for i in (items or [])])

    def _call(self, node: str, tool_name: str, raw_args: dict, requested_by: str) -> ToolResult:
        self._seq += 1
        call_id = f"tc-{self._seq:02d}"
        started = time.perf_counter()
        tool = self._tools.get(tool_name)
        try:
            if tool is None:
                raise ToolError(ToolErrorCode.UNKNOWN_TOOL, f"no tool named {tool_name!r}")
            if tool_name not in self.grants.get(node, frozenset()):
                raise ToolError(
                    ToolErrorCode.NOT_PERMITTED, f"node {node!r} is not granted {tool_name!r}"
                )
            budget = self.budgets.get(node)
            used = self._calls_per_node.get(node, 0)
            if budget is not None and used >= budget:
                raise ToolError(
                    ToolErrorCode.BUDGET_EXHAUSTED, f"{node!r} used its {budget} tool calls"
                )
            self._calls_per_node[node] = used + 1
            try:
                inp = tool.input_model.model_validate(raw_args)
            except ValidationError as exc:
                first = exc.errors()[0]
                where = ".".join(str(x) for x in first["loc"]) or "args"
                raise ToolError(ToolErrorCode.INVALID_ARGS, f"{where}: {first['msg']}") from None
            ctx = ToolContext(client=self.client, call_id=call_id, week=self.week,
                              knowledge=self.knowledge, run_id=self.audit.run_id)
            try:
                output = tool.func(ctx, inp)
            except TechnohealthError as exc:
                mapped = _map_client_error(exc)
                mapped.from_backend = True  # the API refused/failed, not our pre-checks
                raise mapped from exc
            if not isinstance(output, tool.output_model):
                raise ToolError(ToolErrorCode.INTERNAL_ERROR, f"{tool_name} returned wrong type")
        except ToolError as err:
            status = {
                ToolErrorCode.NOT_PERMITTED: "denied",
                ToolErrorCode.UNKNOWN_TOOL: "rejected",
                ToolErrorCode.INVALID_ARGS: "rejected",
                ToolErrorCode.OUT_OF_SCOPE: "rejected",
                ToolErrorCode.BUDGET_EXHAUSTED: "rejected",
            }.get(err.code, "error")
            if getattr(err, "from_backend", False):
                status = "error"  # "rejected"/"denied" are reserved for our own gate
            err.record = self._record(
                call_id, node, tool_name, raw_args, status, requested_by, started,
                error_code=err.code.value,
            )
            raise
        except Exception as exc:  # a bug inside a tool: never swallow, but still audit it
            err = ToolError(ToolErrorCode.INTERNAL_ERROR, type(exc).__name__)
            err.record = self._record(
                call_id, node, tool_name, raw_args, "error", requested_by, started,
                error_code=err.code.value,
            )
            raise err from exc

        items, nbytes = _size(output)
        record = self._record(
            call_id, node, tool_name, raw_args, "no_data" if items == 0 else "ok", requested_by,
            started, result_items=items, result_bytes=nbytes,
            source_ref=getattr(output, "source_ref", None),
        )
        return ToolResult(record=record, output=output)

    def _record(self, call_id, node, tool, raw_args, status, requested_by, started, **extra):
        record = ToolCallRecord(
            id=call_id, node=node, tool=tool, args=_safe_args(raw_args), status=status,
            requested_by=requested_by,
            duration_ms=round((time.perf_counter() - started) * 1000, 2), **extra,
        )
        self.records.append(record)
        fields = record.model_dump(exclude_none=True)
        self.audit.write("tool_call", **fields)
        # INFO: the same metadata as the audit record. No returned data, ever.
        level = logging.INFO if status in ("ok", "no_data") else logging.WARNING
        log.log(level, "tool_call %s", json.dumps(fields, default=str))
        return record

    # -- helpers for nodes --
    def remember_week(self, patient_id, start_utc, end_utc, series_results: Iterable[ToolResult]):
        """Build the in-memory week for investigation tools from get_observations results."""
        cache = WeekCache(patient_id=patient_id, start_utc=start_utc, end_utc=end_utc)
        for res in series_results:
            cache.observations[res.output.modality] = list(res.output.items)
            cache.source_refs[res.output.modality] = res.record.id
        self.week = cache
        return cache


def build_restricted_registry(client, audit: AuditLog | None = None) -> ToolRegistry:
    """Prototype-1 restricted set (design §3.2): D-1..D-6 + I-1 with the default grants."""
    return ToolRegistry(client, audit=audit)
