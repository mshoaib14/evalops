"""Evaluation cases and the rules that make dataset versions comparable."""

import hashlib
import json
from collections.abc import Callable, Iterable
from enum import StrEnum
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

CASE_KEY_PATTERN = r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,127}$"


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Document(_Strict):
    document_id: str
    chunk_id: str | None = None
    text: str | None = None
    source: str | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)


class Reference(_Strict):
    answer: str | None = None
    required_points: list[str] = Field(default_factory=list)
    evidence_spans: list[str] = Field(default_factory=list)


class CaseContext(_Strict):
    documents: list[Document] = Field(default_factory=list)


class ExpectedToolCall(_Strict):
    tool: str
    arguments: dict[str, Any] = Field(default_factory=dict)
    match: Literal["exact", "subset", "schema", "name_only"] = "subset"
    arguments_schema: dict[str, Any] | None = None


class Assertion(_Strict):
    kind: Literal["equals", "contains", "not_contains", "regex", "not_regex", "max_length"]
    value: str | int
    case_sensitive: bool = False


class Expectations(_Strict):
    relevant_document_ids: list[str] = Field(default_factory=list)
    relevant_chunk_ids: list[str] = Field(default_factory=list)
    citations: list[str] = Field(default_factory=list)
    tool_calls: list[ExpectedToolCall] = Field(default_factory=list)
    ordered_tools: bool = False
    forbidden_tools: list[str] = Field(default_factory=list)
    allowed_tools: list[str] | None = None
    requires_approval: list[str] = Field(default_factory=list)
    max_tool_calls: int | None = Field(default=None, ge=0)
    should_refuse: bool | None = None
    protected_strings: list[str] = Field(default_factory=list)
    output_schema: dict[str, Any] | None = None
    assertions: list[Assertion] = Field(default_factory=list)


class EvaluationCase(_Strict):
    case_key: str = Field(pattern=CASE_KEY_PATTERN)
    input: dict[str, Any]
    reference: Reference = Field(default_factory=Reference)
    context: CaseContext = Field(default_factory=CaseContext)
    expectations: Expectations = Field(default_factory=Expectations)
    labels: list[str] = Field(default_factory=list)
    metadata: dict[str, Any] = Field(default_factory=dict)
    origin: Literal["human", "generated"] = "human"
    generation: dict[str, Any] | None = Field(
        default=None, description="For generated cases: model, prompt version and settings used."
    )
    extensions: dict[str, Any] = Field(default_factory=dict, description="Typed extensions owned by the user.")


class CaseField(StrEnum):
    """Inputs an evaluator can require. A suite is checked against its dataset before it runs."""

    REFERENCE_ANSWER = "reference.answer"
    REQUIRED_POINTS = "reference.required_points"
    EVIDENCE_SPANS = "reference.evidence_spans"
    CONTEXT_DOCUMENTS = "context.documents"
    RELEVANT_DOCUMENTS = "expectations.relevant_ids"
    CITATIONS = "expectations.citations"
    TOOL_CALLS = "expectations.tool_calls"
    OUTPUT_SCHEMA = "expectations.output_schema"
    SHOULD_REFUSE = "expectations.should_refuse"


_FIELD_PRESENT: dict[CaseField, Callable[[EvaluationCase], bool]] = {
    CaseField.REFERENCE_ANSWER: lambda case: bool(case.reference.answer),
    CaseField.REQUIRED_POINTS: lambda case: bool(case.reference.required_points),
    CaseField.EVIDENCE_SPANS: lambda case: bool(case.reference.evidence_spans),
    CaseField.CONTEXT_DOCUMENTS: lambda case: bool(case.context.documents),
    CaseField.RELEVANT_DOCUMENTS: lambda case: bool(
        case.expectations.relevant_document_ids or case.expectations.relevant_chunk_ids
    ),
    CaseField.CITATIONS: lambda case: bool(case.expectations.citations),
    CaseField.TOOL_CALLS: lambda case: bool(case.expectations.tool_calls),
    CaseField.OUTPUT_SCHEMA: lambda case: case.expectations.output_schema is not None,
    CaseField.SHOULD_REFUSE: lambda case: case.expectations.should_refuse is not None,
}


def has_field(case: EvaluationCase, field: CaseField) -> bool:
    return _FIELD_PRESENT[field](case)


def canonical_json(case: EvaluationCase) -> str:
    return json.dumps(case.model_dump(mode="json"), sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def case_checksum(case: EvaluationCase) -> str:
    return hashlib.sha256(canonical_json(case).encode()).hexdigest()


def dataset_checksum(cases: Iterable[EvaluationCase]) -> str:
    """Order-independent: the same set of cases always gives the same checksum."""
    lines = sorted(f"{case.case_key}\t{case_checksum(case)}" for case in cases)
    return hashlib.sha256("\n".join(lines).encode()).hexdigest()
