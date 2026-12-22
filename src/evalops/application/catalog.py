"""Integrations, judges (with calibration), suites, model prices."""

import uuid
from typing import Any, Literal

from pydantic import BaseModel, Field, ValidationError
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from evalops.adapters.http import HttpApplicationConfig
from evalops.adapters.python import is_allowed
from evalops.application.context import ServiceContext, get_owned
from evalops.core.config import Settings
from evalops.core.errors import AccessDeniedError, ConflictError, InvalidInputError
from evalops.domain.access import Scope
from evalops.domain.evaluation import EvaluatorKind
from evalops.domain.experiments import SideEffects
from evalops.evaluation.calibration import CalibrationReport, LabelPair, LabelType, calibrate
from evalops.evaluation.engine.registry import build
from evalops.evaluation.judges.config import JudgeConfig
from evalops.infrastructure.database.models import Integration, JudgeCalibration, JudgeRow, ModelPrice, Suite
from evalops.local.suite import EvaluatorEntry
from evalops.security.egress import EgressPolicy


class HubSource(BaseModel):
    base_url: str
    credential: str


class IntegrationInput(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    kind: Literal["http", "python"]
    config: dict[str, Any]
    # Unknown side effects are treated as unsafe: such runs are never retried (ADR-007).
    side_effects: SideEffects = SideEffects.UNSAFE
    hub: HubSource | None = Field(default=None, description="Read tool calls for each case from an MCP hub.")


class SuiteInput(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    evaluators: list[EvaluatorEntry] = Field(min_length=1, max_length=50)
    judge_id: uuid.UUID | None = None


class CalibrationInput(BaseModel):
    label_type: LabelType
    pairs: list[LabelPair] = Field(min_length=1, max_length=10_000)
    scale: list[str] = Field(default_factory=list, description="Ordinal labels from worst to best.")


class PriceInput(BaseModel):
    model: str = Field(min_length=1, max_length=200)
    input_per_million: float = Field(ge=0)
    output_per_million: float = Field(ge=0)


def egress_policy(settings: Settings) -> EgressPolicy:
    return EgressPolicy(allow_insecure_http=settings.allow_insecure_http, trusted_hosts=settings.trusted_internal_hosts)


def validate_integration(data: IntegrationInput, settings: Settings) -> dict[str, Any]:
    policy = egress_policy(settings)
    if data.hub is not None:
        policy.validate_url(data.hub.base_url)
    if data.kind == "python":
        target = data.config.get("target")
        if not isinstance(target, str) or not is_allowed(target, settings.allowed_python_targets):
            raise InvalidInputError("python targets must be on this deployment's allowlist")
        return {"target": target}
    try:
        config = HttpApplicationConfig.model_validate({**data.config, "side_effects": data.side_effects})
    except ValidationError as exc:
        raise InvalidInputError("invalid HTTP integration", details={"errors": exc.errors()}) from exc
    policy.validate_url(config.url)
    return config.model_dump(mode="json")


async def create_integration(context: ServiceContext, data: IntegrationInput, settings: Settings) -> Integration:
    context.require(Scope.PROJECTS_MANAGE)
    integration = Integration(
        organization_id=context.organization_id,
        project_id=context.project(),
        name=data.name,
        kind=data.kind,
        config=validate_integration(data, settings),
        side_effects=data.side_effects.value,
        hub=data.hub.model_dump() if data.hub else None,
        created_by=context.actor,
    )
    context.session.add(integration)
    await _flush_unique(context, f"an integration named '{data.name}' exists")
    context.audit("integration.created", "integration", integration.id, kind=data.kind)
    return integration


async def _flush_unique(context: ServiceContext, message: str) -> None:
    try:
        await context.session.flush()
    except IntegrityError as exc:
        raise ConflictError(message) from exc


async def list_rows[T](context: ServiceContext, model: type[T]) -> list[T]:
    query = select(model).where(model.project_id == context.project()).order_by(model.created_at)  # type: ignore[attr-defined]
    return list(await context.session.scalars(query))


async def create_judge(context: ServiceContext, config: JudgeConfig, settings: Settings) -> JudgeRow:
    context.require(Scope.PROJECTS_MANAGE)
    if config.provider == "recorded":
        raise InvalidInputError("recorded judges are for local runs only")
    if config.base_url:
        egress_policy(settings).validate_url(config.base_url)
    judge = JudgeRow(
        organization_id=context.organization_id,
        project_id=context.project(),
        name=config.name,
        version=config.version,
        config=config.model_dump(mode="json"),
        created_by=context.actor,
    )
    context.session.add(judge)
    await _flush_unique(context, f"judge {config.key} exists; judges are versioned, publish a new version")
    context.audit("judge.created", "judge", judge.id, key=config.key, model=config.model)
    return judge


async def calibrate_judge(context: ServiceContext, judge_id: uuid.UUID, data: CalibrationInput) -> CalibrationReport:
    context.require(Scope.REVIEWS_WRITE)
    judge = await get_owned(context, JudgeRow, judge_id, "judge")
    try:
        report = calibrate(data.pairs, data.label_type, data.scale)
    except (KeyError, ValueError) as exc:
        raise InvalidInputError(f"labels do not fit the label type: {exc}") from exc
    context.session.add(
        JudgeCalibration(
            organization_id=context.organization_id,
            project_id=context.project(),
            judge_id=judge.id,
            status=report.status.value,
            pairs=report.pairs,
            report=report.model_dump(mode="json"),
            created_by=context.actor,
        )
    )
    context.audit("judge.calibrated", "judge", judge.id, status=report.status.value, pairs=report.pairs)
    return report


async def create_suite(context: ServiceContext, data: SuiteInput) -> Suite:
    context.require(Scope.SUITES_WRITE)
    evaluators = [build(entry.name, entry.version, entry.config) for entry in data.evaluators]
    needs_judge = any(evaluator.kind is EvaluatorKind.MODEL for evaluator in evaluators)
    if needs_judge and data.judge_id is None:
        raise InvalidInputError("this suite has model-based evaluators and needs a judge_id")
    if data.judge_id is not None:
        await get_owned(context, JudgeRow, data.judge_id, "judge")
    latest = await context.session.scalar(
        select(func.coalesce(func.max(Suite.version), 0)).where(
            Suite.project_id == context.project(), Suite.name == data.name
        )
    )
    suite = Suite(
        organization_id=context.organization_id,
        project_id=context.project(),
        name=data.name,
        version=(latest or 0) + 1,
        evaluators=[
            {"name": e.name, "version": e.version, "config": e.config.model_dump(mode="json")} for e in evaluators
        ],
        judge_id=data.judge_id,
        created_by=context.actor,
    )
    context.session.add(suite)
    await _flush_unique(context, "another suite version was created at the same time; retry")
    context.audit("suite.created", "suite", suite.id, name=data.name, version=suite.version)
    return suite


async def put_price(context: ServiceContext, data: PriceInput) -> ModelPrice:
    if not context.principal.owner:
        raise AccessDeniedError("only organization owners set model prices")
    price = await context.session.scalar(select(ModelPrice).where(ModelPrice.model == data.model))
    if price is None:
        price = ModelPrice(organization_id=context.organization_id, **data.model_dump())
        context.session.add(price)
    else:
        price.input_per_million, price.output_per_million = data.input_per_million, data.output_per_million
    await context.session.flush()
    context.audit("price.set", "model_price", price.id, model=data.model)
    return price


async def price_table(context: ServiceContext) -> dict[str, tuple[float, float]]:
    rows = await context.session.scalars(select(ModelPrice))
    return {row.model: (row.input_per_million, row.output_per_million) for row in rows}
