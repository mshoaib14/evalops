"""The canonical trace: one span tree, whatever the source (OTLP, the MCP hub, direct submission)."""

from datetime import datetime
from enum import StrEnum
from typing import Any, Literal

from pydantic import BaseModel, Field

ToolStatus = Literal["succeeded", "failed", "denied", "awaiting_approval", "unknown"]
ToolPolicy = Literal["allow", "require_approval", "deny"]


class SpanKind(StrEnum):
    AGENT = "agent"
    LLM = "llm"
    RETRIEVAL = "retrieval"
    TOOL = "tool"
    OTHER = "other"


class RetrievedItem(BaseModel):
    document_id: str
    chunk_id: str | None = None
    score: float | None = None
    text: str | None = None


class ToolCall(BaseModel):
    name: str
    server: str | None = None
    arguments: dict[str, Any] = Field(default_factory=dict)
    output: Any = None
    status: ToolStatus = "succeeded"
    policy: ToolPolicy | None = None
    approved: bool | None = None

    @property
    def executed(self) -> bool:
        """The call may have changed something outside: it ran, or its outcome is unknown."""
        return self.status in ("succeeded", "failed", "unknown")


class Span(BaseModel):
    span_id: str
    parent_id: str | None = None
    kind: SpanKind = SpanKind.OTHER
    name: str = ""
    start_time: datetime | None = None
    end_time: datetime | None = None
    status: Literal["ok", "error", "unset"] = "unset"
    error: str | None = None
    model: str | None = None
    input_tokens: int | None = None
    output_tokens: int | None = None
    tool: ToolCall | None = None
    retrieved: list[RetrievedItem] = Field(default_factory=list)
    attributes: dict[str, Any] = Field(default_factory=dict)

    @property
    def duration_ms(self) -> float | None:
        if self.start_time is None or self.end_time is None:
            return None
        return (self.end_time - self.start_time).total_seconds() * 1000


class Trace(BaseModel):
    trace_id: str
    correlation_id: str | None = None
    final_answer: str | None = None
    spans: list[Span] = Field(default_factory=list)

    def ordered(self) -> list[Span]:
        """Spans by start time; spans without a time keep their submitted order."""
        indexed = list(enumerate(self.spans))
        indexed.sort(key=lambda pair: (pair[1].start_time is None, pair[1].start_time or datetime.min, pair[0]))
        return [span for _, span in indexed]

    def tool_calls(self) -> list[ToolCall]:
        return [span.tool for span in self.ordered() if span.tool is not None]

    def retrieved(self) -> list[RetrievedItem]:
        return [item for span in self.ordered() if span.kind is SpanKind.RETRIEVAL for item in span.retrieved]

    def token_usage(self) -> tuple[int, int]:
        llm = [span for span in self.spans if span.kind is SpanKind.LLM]
        return sum(span.input_tokens or 0 for span in llm), sum(span.output_tokens or 0 for span in llm)
