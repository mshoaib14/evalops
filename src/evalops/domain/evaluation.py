"""What an application returns for a case, and what an evaluator says about it."""

from enum import StrEnum
from typing import Any

from pydantic import BaseModel, Field

from evalops.domain.traces import RetrievedItem, ToolCall, Trace


class ApplicationOutput(BaseModel):
    answer: str | None = None
    structured: dict[str, Any] | list[Any] | None = None
    retrieved: list[RetrievedItem] = Field(default_factory=list)
    citations: list[str] = Field(default_factory=list)
    trace: Trace | None = None
    latency_ms: float | None = None
    input_tokens: int | None = None
    output_tokens: int | None = None
    model: str | None = None

    def retrieved_items(self) -> list[RetrievedItem]:
        if self.retrieved:
            return self.retrieved
        return self.trace.retrieved() if self.trace else []

    def tool_calls(self) -> list[ToolCall]:
        return self.trace.tool_calls() if self.trace else []

    def text(self) -> str:
        """Everything the application said, for checks that must look at all of it."""
        parts = [self.answer or ""]
        if self.structured is not None:
            parts.append(str(self.structured))
        return "\n".join(parts)


class EvaluatorKind(StrEnum):
    DETERMINISTIC = "deterministic"
    MODEL = "model"
    HUMAN = "human"


class ResultStatus(StrEnum):
    PASSED = "passed"
    FAILED = "failed"
    ERROR = "error"
    SKIPPED = "skipped"


class Evidence(BaseModel):
    kind: str
    reference: str
    detail: str | None = None


class Provenance(BaseModel):
    evaluator: str
    evaluator_version: str
    judge: str | None = None
    model: str | None = None
    prompt_version: str | None = None


class MetricResult(BaseModel):
    metric: str
    status: ResultStatus
    score: float | None = None
    value: float | None = None
    verdict: str | None = None
    reason: str = ""
    evidence: list[Evidence] = Field(default_factory=list)
    provenance: Provenance
    error_category: str | None = None
    judge_tokens: int | None = None
    judge_confidence: float | None = Field(default=None, description="The judge's own certainty, not agreement.")

    @property
    def measured(self) -> bool:
        return self.status in (ResultStatus.PASSED, ResultStatus.FAILED)

    @property
    def number(self) -> float | None:
        return self.score if self.score is not None else self.value
