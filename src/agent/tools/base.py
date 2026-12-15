"""Tool definition, call context and call record."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict

from sandbox.models import Observation


@dataclass(frozen=True)
class Tool:
    """A read-only tool. ``description`` is written for the LLM (and humans reading docs)."""

    name: str
    description: str
    input_model: type[BaseModel]
    output_model: type[BaseModel]
    func: Callable[[ToolContext, BaseModel], BaseModel]
    kind: Literal["data", "investigation", "knowledge"]
    source: str  # sandbox endpoint (data tools) or the in-memory stream it reads (investigation)
    read_only: bool = True

    def llm_spec(self) -> dict:
        """What an LLM sees: name, description, JSON input schema (generated from the model)."""
        return {
            "name": self.name,
            "description": self.description,
            "input_schema": self.input_model.model_json_schema(),
        }


@dataclass
class WeekCache:
    """The patient-week already loaded by the data tools, served to investigation tools from
    memory (design §3.1): they cannot reach another patient or time window, and cost no API
    calls."""

    patient_id: str
    start_utc: datetime
    end_utc: datetime
    observations: dict[str, list[Observation]] = field(default_factory=dict)
    source_refs: dict[str, str] = field(default_factory=dict)  # modality -> loader call id


@dataclass
class ToolContext:
    client: object  # TechnohealthClient (read-only)
    call_id: str
    week: WeekCache | None = None
    knowledge: object | None = None  # knowledge.services.KnowledgeServices (P2 knowledge tools)
    run_id: str | None = None  # the run this call belongs to (audit attribution)


class ToolCallRecord(BaseModel):
    """One audited tool call. Contains arguments and sizes, never returned patient data.
    Also the ``ToolCallRecord`` of the agent state (design §2.4)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    id: str
    node: str
    tool: str
    args: dict
    status: Literal["ok", "no_data", "denied", "rejected", "error"]
    requested_by: Literal["code", "llm"]
    duration_ms: float
    result_items: int | None = None
    result_bytes: int | None = None
    error_code: str | None = None
    source_ref: str | None = None


@dataclass(frozen=True)
class ToolResult:
    record: ToolCallRecord
    output: BaseModel
