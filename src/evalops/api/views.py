"""Response shapes. Rows are read through ``from_attributes``; nothing secret is ever on a row."""

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict

from evalops.evaluation.gating import GateReport


class View(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class ProjectView(View):
    id: uuid.UUID
    slug: str
    name: str
    description: str | None
    created_by: str
    created_at: datetime


class MemberView(View):
    id: uuid.UUID
    subject: str
    role: str
    created_at: datetime


class ApiKeyView(View):
    id: uuid.UUID
    name: str
    key_prefix: str
    scopes: list[str]
    created_by: str
    created_at: datetime
    expires_at: datetime | None
    revoked_at: datetime | None


class ApiKeyCreated(ApiKeyView):
    key: str


class DatasetView(View):
    id: uuid.UUID
    name: str
    description: str | None
    created_by: str
    created_at: datetime


class DatasetVersionView(View):
    id: uuid.UUID
    dataset_id: uuid.UUID
    number: int
    parent_id: uuid.UUID | None
    checksum: str
    case_count: int
    notes: str | None
    created_by: str
    created_at: datetime
    purged_at: datetime | None


class IntegrationView(View):
    id: uuid.UUID
    name: str
    kind: str
    config: dict[str, Any]
    side_effects: str
    hub: dict[str, Any] | None
    created_at: datetime


class JudgeView(View):
    id: uuid.UUID
    name: str
    version: str
    config: dict[str, Any]
    created_at: datetime


class SuiteView(View):
    id: uuid.UUID
    name: str
    version: int
    evaluators: list[dict[str, Any]]
    judge_id: uuid.UUID | None
    created_at: datetime


class ExperimentView(View):
    id: uuid.UUID
    name: str
    status: str
    suite_id: uuid.UUID
    dataset_version_id: uuid.UUID
    integration_id: uuid.UUID
    case_count: int
    max_concurrency: int
    max_attempts: int
    judge_budget_tokens: int | None
    judge_tokens_used: int
    created_by: str
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None
    runs: dict[str, int] = {}


class RunView(View):
    id: uuid.UUID
    case_key: str
    status: str
    side_effects: str
    attempts: int
    correlation_id: str
    error: str | None
    started_at: datetime | None
    finished_at: datetime | None


class StoredResultView(View):
    id: uuid.UUID
    run_id: uuid.UUID
    metric: str
    status: str
    score: float | None
    value: float | None
    verdict: str | None
    reason: str


class BaselineView(View):
    id: uuid.UUID
    name: str
    experiment_id: uuid.UUID
    active: bool
    created_at: datetime


class GateView(View):
    id: uuid.UUID
    name: str
    version: int
    definition: dict[str, Any]
    created_at: datetime


class GateEvaluationView(View):
    id: uuid.UUID
    gate_id: uuid.UUID
    experiment_id: uuid.UUID
    baseline_id: uuid.UUID | None
    outcome: str
    report: GateReport
    created_at: datetime


class ReviewView(View):
    id: uuid.UUID
    reviewer: str
    score: float | None
    verdict: str | None
    feedback: str | None
    disagrees_with_evaluator: bool
    created_at: datetime


class TraceView(View):
    id: uuid.UUID
    trace_id: str
    correlation_id: str | None
    source: str
    run_id: uuid.UUID | None
    created_at: datetime


class AuditEventView(View):
    id: uuid.UUID
    actor: str
    action: str
    target_type: str
    target_id: str | None
    details: dict[str, Any]
    correlation_id: str | None
    created_at: datetime


class PriceView(View):
    model: str
    input_per_million: float
    output_per_million: float


class EvaluatorInfo(BaseModel):
    name: str
    version: str
    kind: str
    metrics: list[str]
    requires: list[str]
    description: str
    config_schema: dict[str, Any]
