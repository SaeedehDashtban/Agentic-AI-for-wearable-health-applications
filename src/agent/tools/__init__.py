"""Read-only tools (design §3). Prototype-1 restricted set: D-1..D-6 (data, called by code)
and I-1 (investigation, the only tool the LLM sees). Every call goes through ToolRegistry."""

from agent.tools.base import Tool, ToolCallRecord, ToolContext, ToolResult, WeekCache
from agent.tools.models import ToolError, ToolErrorCode
from agent.tools.registry import DEFAULT_GRANTS, ToolRegistry, build_restricted_registry

__all__ = [
    "DEFAULT_GRANTS",
    "Tool",
    "ToolCallRecord",
    "ToolContext",
    "ToolError",
    "ToolErrorCode",
    "ToolRegistry",
    "ToolResult",
    "WeekCache",
    "build_restricted_registry",
]
