"""Experiments: a suite run over one dataset version against one integration."""

import uuid
from datetime import UTC, datetime
from typing import Any

from pydantic import BaseModel, Field
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from evalops.application.catalog import price_table
from evalops.application.context import ServiceContext, get_owned
from evalops.core.errors import ConflictError, InvalidInputError
from evalops.domain.access import Scope
from evalops.domain.evaluation import ApplicationOutput, MetricResult
from evalops.domain.experiments import (
    EXPERIMENT_TRANSITIONS,
    TERMINAL_RUN_STATUSES,
    ExperimentStatus,
    RunStatus,
)
from evalops.evaluation.results import CaseResult, EvaluatorRef, ResultSet
from evalops.infrastructure.database.models import (
    DatasetVersion,
    EvaluationCaseRow,
    EvaluationResultRow,
    Experiment,
    ExperimentRun,
    Integration,
    JudgeRow,
    Suite,
)


class ExperimentInput(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    suite_id: uuid.UUID
    dataset_version_id: uuid.UUID
    integration_id: uuid.UUID
    max_concurrency: int = Field(default=4, ge=1, le=64)
    max_attempts: int = Field(default=2, ge=1, le=5)
    judge_budget_tokens: int | None = Field(default=None, ge=1)
    idempotency_key: str | None = Field(default=None, min_length=8, max_length=128)


def _same_request(experiment: Experiment, data: ExperimentInput) -> bool:
    return (experiment.suite_id, experiment.dataset_version_id, experiment.integration_id) == (
        data.suite_id,
        data.dataset_version_id,
        data.integration_id,
    )


async def _snapshot(context: ServiceContext, data: ExperimentInput) -> tuple[dict[str, Any], DatasetVersion, str]:
    suite = await get_owned(context, Suite, data.suite_id, "suite")
    version = await get_owned(context, DatasetVersion, data.dataset_version_id, "dataset version")
    integration = await get_owned(context, Integration, data.integration_id, "integration")
    if version.purged_at is not None:
        raise ConflictError("this dataset version was purged")
    judge = await context.session.get(JudgeRow, suite.judge_id) if suite.judge_id else None
    snapshot = {
        "suite": {"id": str(suite.id), "name": suite.name, "version": suite.version, "evaluators": suite.evaluators},
        "judge": judge.config if judge else None,
        "integration": {
            "id": str(integration.id),
            "name": integration.name,
            "kind": integration.kind,
            "config": integration.config,
            "side_effects": integration.side_effects,
            "hub": integration.hub,
        },
        "dataset": {"version_id": str(version.id), "number": version.number, "checksum": version.checksum},
        "prices": {model: list(price) for model, price in (await price_table(context)).items()},
    }
    return snapshot, version, integration.side_effects


async def create_experiment(context: ServiceContext, data: ExperimentInput) -> tuple[Experiment, bool]:
    """Returns the experiment and whether it was created now (False: an idempotent repeat)."""
    context.require(Scope.EXPERIMENTS_RUN)
    if data.idempotency_key:
        existing = await context.session.scalar(
            select(Experiment).where(
                Experiment.project_id == context.project(), Experiment.idempotency_key == data.idempotency_key
            )
        )
        if existing is not None:
            if not _same_request(existing, data):
                raise ConflictError("this idempotency key was used for a different experiment")
            return existing, False
    snapshot, version, side_effects = await _snapshot(context, data)
    experiment = Experiment(
        organization_id=context.organization_id,
        project_id=context.project(),
        name=data.name,
        suite_id=data.suite_id,
        dataset_version_id=data.dataset_version_id,
        integration_id=data.integration_id,
        status=ExperimentStatus.QUEUED.value,
        config_snapshot=snapshot,
        idempotency_key=data.idempotency_key,
        case_count=version.case_count,
        max_concurrency=data.max_concurrency,
        max_attempts=data.max_attempts,
        judge_budget_tokens=data.judge_budget_tokens,
        created_by=context.actor,
    )
    context.session.add(experiment)
    await context.session.flush()
    await _create_runs(context, experiment, version, side_effects)
    context.audit("experiment.created", "experiment", experiment.id, cases=version.case_count)
    return experiment, True


async def _create_runs(context: ServiceContext, experiment: Experiment, version: DatasetVersion, side: str) -> None:
    cases = await context.session.execute(
        select(EvaluationCaseRow.id, EvaluationCaseRow.case_key).where(EvaluationCaseRow.version_id == version.id)
    )
    context.session.add_all(
        ExperimentRun(
            organization_id=context.organization_id,
            experiment_id=experiment.id,
            case_id=case_id,
            case_key=case_key,
            status=RunStatus.PENDING.value,
            side_effects=side,
            correlation_id=f"eo-{uuid.uuid4().hex}",
        )
        for case_id, case_key in cases
    )
    await context.session.flush()


async def run_counts(session: AsyncSession, experiment_id: uuid.UUID) -> dict[str, int]:
    rows = await session.execute(
        select(ExperimentRun.status, func.count())
        .where(ExperimentRun.experiment_id == experiment_id)
        .group_by(ExperimentRun.status)
    )
    return {status: count for status, count in rows.all()}


async def finalize(session: AsyncSession, experiment: Experiment) -> None:
    """Closes the experiment once no run can still change."""
    counts = await run_counts(session, experiment.id)
    open_runs = sum(n for status, n in counts.items() if RunStatus(status) not in TERMINAL_RUN_STATUSES)
    if open_runs:
        return
    current = ExperimentStatus(experiment.status)
    target = ExperimentStatus.CANCELLED if current is ExperimentStatus.CANCELLING else ExperimentStatus.COMPLETED
    if EXPERIMENT_TRANSITIONS.allows(current, target):
        experiment.status = target.value
        experiment.finished_at = datetime.now(UTC)


async def cancel_experiment(context: ServiceContext, experiment_id: uuid.UUID) -> Experiment:
    context.require(Scope.EXPERIMENTS_RUN)
    experiment = await get_owned(context, Experiment, experiment_id, "experiment")
    current = ExperimentStatus(experiment.status)
    if current in (ExperimentStatus.CANCELLING, ExperimentStatus.CANCELLED):
        return experiment
    EXPERIMENT_TRANSITIONS.check(current, ExperimentStatus.CANCELLING)
    experiment.status = ExperimentStatus.CANCELLING.value
    await context.session.execute(
        update(ExperimentRun)
        .where(ExperimentRun.experiment_id == experiment.id, ExperimentRun.status == RunStatus.PENDING.value)
        .values(status=RunStatus.CANCELLED.value, finished_at=func.now())
    )
    await finalize(context.session, experiment)
    context.audit("experiment.cancelled", "experiment", experiment.id)
    return experiment


async def list_experiments(context: ServiceContext, limit: int, offset: int) -> list[Experiment]:
    query = (
        select(Experiment)
        .where(Experiment.project_id == context.project())
        .order_by(Experiment.created_at.desc())
        .limit(limit)
        .offset(offset)
    )
    return list(await context.session.scalars(query))


async def list_runs(context: ServiceContext, experiment_id: uuid.UUID, limit: int, offset: int) -> list[ExperimentRun]:
    experiment = await get_owned(context, Experiment, experiment_id, "experiment")
    query = (
        select(ExperimentRun)
        .where(ExperimentRun.experiment_id == experiment.id)
        .order_by(ExperimentRun.case_key)
        .limit(limit)
        .offset(offset)
    )
    return list(await context.session.scalars(query))


async def run_results(
    context: ServiceContext, experiment_id: uuid.UUID, run_id: uuid.UUID
) -> list[EvaluationResultRow]:
    """The stored metric results of one run, with the ids reviews refer to."""
    experiment = await get_owned(context, Experiment, experiment_id, "experiment")
    query = (
        select(EvaluationResultRow)
        .where(EvaluationResultRow.experiment_id == experiment.id, EvaluationResultRow.run_id == run_id)
        .order_by(EvaluationResultRow.metric)
    )
    return list(await context.session.scalars(query))


def result_from_row(row: EvaluationResultRow) -> MetricResult:
    return MetricResult.model_validate(
        {
            "metric": row.metric,
            "status": row.status,
            "score": row.score,
            "value": row.value,
            "verdict": row.verdict,
            "reason": row.reason,
            "evidence": row.evidence,
            "provenance": row.provenance,
            "error_category": row.error_category,
            "judge_tokens": row.judge_tokens,
            "judge_confidence": row.judge_confidence,
        }
    )


async def load_result_set(session: AsyncSession, experiment: Experiment) -> ResultSet:
    runs = list(await session.scalars(select(ExperimentRun).where(ExperimentRun.experiment_id == experiment.id)))
    rows = await session.scalars(select(EvaluationResultRow).where(EvaluationResultRow.experiment_id == experiment.id))
    by_run: dict[uuid.UUID, list[MetricResult]] = {}
    for row in rows:
        by_run.setdefault(row.run_id, []).append(result_from_row(row))
    snapshot = experiment.config_snapshot
    judge = snapshot.get("judge")
    return ResultSet(
        name=experiment.name,
        dataset_checksum=snapshot["dataset"]["checksum"],
        dataset_version=str(snapshot["dataset"]["number"]),
        evaluators=[EvaluatorRef.model_validate(ref) for ref in snapshot["suite"]["evaluators"]],
        judges=[f"{judge['name']}@{judge['version']}"] if judge else [],
        application={"integration": snapshot["integration"]["name"]},
        cases=[
            CaseResult(
                case_key=run.case_key,
                status=RunStatus(run.status),
                metrics=sorted(by_run.get(run.id, []), key=lambda result: result.metric),
                output=ApplicationOutput.model_validate(run.output) if run.output else None,
                error=run.error,
            )
            for run in sorted(runs, key=lambda item: item.case_key)
        ],
    )


async def experiment_results(context: ServiceContext, experiment_id: uuid.UUID) -> ResultSet:
    experiment = await get_owned(context, Experiment, experiment_id, "experiment")
    return await load_result_set(context.session, experiment)


def require_finished(experiment: Experiment) -> None:
    if ExperimentStatus(experiment.status) not in (ExperimentStatus.COMPLETED, ExperimentStatus.CANCELLED):
        raise InvalidInputError(f"experiment is {experiment.status}; wait until it completes")
