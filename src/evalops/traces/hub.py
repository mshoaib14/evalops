"""Reads tool executions from the MCP Integration Hub and maps them to canonical tool spans.

The hub records every tool call it brokers, with policy decisions, approval
state and redacted arguments. EvalOps sends each case's correlation id with the
application call; the hub keeps it on the executions the agent makes.
"""

from datetime import datetime
from typing import Any
from uuid import UUID

import httpx
from pydantic import BaseModel

from evalops.core.errors import ApplicationCallError
from evalops.core.redaction import redact
from evalops.domain.traces import Span, SpanKind, ToolCall, ToolPolicy, ToolStatus, Trace

HUB_API_PREFIX = "/api/v1"
HUB_PAGE_LIMIT = 200

_STATUS: dict[str, ToolStatus] = {
    "SUCCEEDED": "succeeded",
    "FAILED": "failed",
    "UNKNOWN_OUTCOME": "unknown",
    "AWAITING_APPROVAL": "awaiting_approval",
    "CANCELLED": "denied",
}
# The hub runs an approval-gated call only after approval, so a call that reached these states was approved.
_RAN = frozenset({"RUNNING", "SUCCEEDED", "FAILED", "UNKNOWN_OUTCOME"})


class HubExecution(BaseModel):
    id: UUID
    server_id: UUID
    tool_id: UUID
    correlation_id: str
    operation_type: str
    execution_status: str
    input_redacted: dict[str, Any]
    output_redacted: dict[str, Any] | None = None
    policy_decision: dict[str, Any] | None = None
    error_category: str | None = None
    error_message: str | None = None
    attempts: int = 1
    started_at: datetime
    completed_at: datetime | None = None
    duration_ms: int | None = None


def _policy(execution: HubExecution) -> ToolPolicy | None:
    effect = (execution.policy_decision or {}).get("effect")
    return effect if effect in ("allow", "require_approval", "deny") else None


def _status(execution: HubExecution) -> ToolStatus:
    if _policy(execution) == "deny":
        return "denied"
    return _STATUS.get(execution.execution_status, "unknown")


def map_execution(execution: HubExecution, tool_name: str, server_name: str) -> Span:
    policy = _policy(execution)
    approved = execution.execution_status in _RAN if policy == "require_approval" else None
    status = _status(execution)
    return Span(
        span_id=str(execution.id),
        kind=SpanKind.TOOL,
        name=tool_name,
        start_time=execution.started_at,
        end_time=execution.completed_at,
        status="error" if status == "failed" else "ok",
        error=execution.error_message,
        tool=ToolCall(
            name=tool_name,
            server=server_name,
            arguments=redact(execution.input_redacted),
            output=redact(execution.output_redacted),
            status=status,
            policy=policy,
            approved=approved,
        ),
        attributes={
            "mcp.execution_id": str(execution.id),
            "mcp.correlation_id": execution.correlation_id,
            "mcp.operation_type": execution.operation_type,
            "mcp.attempts": execution.attempts,
            "mcp.error_category": execution.error_category,
        },
    )


class HubTraceSource:
    """Fetches the hub executions that carry one correlation id. Read-only; uses a hub reader token."""

    def __init__(self, client: httpx.AsyncClient, base_url: str, token: str) -> None:
        self._client = client
        self._base = base_url.rstrip("/") + HUB_API_PREFIX
        self._headers = {"Authorization": f"Bearer {token}"}
        self._names: dict[tuple[str, UUID], str] = {}

    async def _get(self, path: str, params: dict[str, Any] | None = None) -> Any:
        try:
            response = await self._client.get(f"{self._base}{path}", headers=self._headers, params=params)
        except httpx.HTTPError as exc:
            raise ApplicationCallError(f"MCP hub unreachable ({type(exc).__name__})") from exc
        if response.status_code >= 400:
            raise ApplicationCallError(f"MCP hub returned HTTP {response.status_code}")
        return response.json()

    async def _name(self, kind: str, identifier: UUID, field: str) -> str:
        key = (kind, identifier)
        if key not in self._names:
            self._names[key] = str((await self._get(f"/{kind}/{identifier}"))[field])
        return self._names[key]

    async def trace(self, correlation_id: str) -> Trace:
        # The hub's list filters by status only, so the correlation id is matched here.
        rows = await self._get("/executions", {"limit": HUB_PAGE_LIMIT})
        executions = [HubExecution.model_validate(row) for row in rows if row.get("correlation_id") == correlation_id]
        spans = [
            map_execution(
                execution,
                await self._name("tools", execution.tool_id, "name"),
                await self._name("servers", execution.server_id, "slug"),
            )
            for execution in sorted(executions, key=lambda item: item.started_at)
        ]
        return Trace(trace_id=f"hub-{correlation_id}", correlation_id=correlation_id, spans=spans)
