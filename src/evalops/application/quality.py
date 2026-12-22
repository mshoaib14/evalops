"""Baselines, comparisons, quality gates, human reviews and reports."""

import uuid

from pydantic import BaseModel, Field
from sqlalchemy import func, select, update

from evalops.application.context import ServiceContext, get_owned
from evalops.application.experiments import experiment_results, load_result_set, require_finished
from evalops.core.errors import NotFoundError
from evalops.domain.access import Scope
from evalops.domain.gates import GateDefinition
from evalops.evaluation.calibration import CalibrationStatus
from evalops.evaluation.compare import Comparison, compare
from evalops.evaluation.gating import GateReport, evaluate_gate
from evalops.evaluation.results import ResultSet
from evalops.infrastructure.database.models import (
    Baseline,
    EvaluationResultRow,
    Experiment,
    GateEvaluation,
    HumanReview,
    JudgeCalibration,
    JudgeRow,
    QualityGate,
)
from evalops.reporting.report import Report, build_report


class BaselineInput(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    experiment_id: uuid.UUID


class GateEvaluationInput(BaseModel):
    experiment_id: uuid.UUID
    baseline: str | None = Field(default=None, description="Name of the active baseline to compare with.")


class ReviewInput(BaseModel):
    score: float | None = Field(default=None, ge=0, le=1)
    verdict: str | None = Field(default=None, max_length=40)
    feedback: str | None = Field(default=None, max_length=8000)
    disagrees_with_evaluator: bool = False


async def set_baseline(context: ServiceContext, data: BaselineInput) -> Baseline:
    context.require(Scope.BASELINES_MANAGE)
    experiment = await get_owned(context, Experiment, data.experiment_id, "experiment")
    require_finished(experiment)
    await context.session.execute(
        update(Baseline)
        .where(Baseline.project_id == context.project(), Baseline.name == data.name, Baseline.active)
        .values(active=False)
    )
    baseline = Baseline(
        organization_id=context.organization_id,
        project_id=context.project(),
        name=data.name,
        experiment_id=experiment.id,
        created_by=context.actor,
    )
    context.session.add(baseline)
    await context.session.flush()
    context.audit("baseline.set", "baseline", baseline.id, name=data.name, experiment=str(experiment.id))
    return baseline


async def active_baseline(context: ServiceContext, name: str) -> Baseline:
    baseline = await context.session.scalar(
        select(Baseline).where(Baseline.project_id == context.project(), Baseline.name == name, Baseline.active)
    )
    if baseline is None:
        raise NotFoundError(f"no active baseline named '{name}'")
    return baseline


async def baseline_results(context: ServiceContext, name: str) -> tuple[Baseline, ResultSet]:
    baseline = await active_baseline(context, name)
    experiment = await get_owned(context, Experiment, baseline.experiment_id, "experiment")
    return baseline, await load_result_set(context.session, experiment)


async def compare_experiments(
    context: ServiceContext, experiment_id: uuid.UUID, baseline: str | None, other_id: uuid.UUID | None
) -> Comparison:
    current = await experiment_results(context, experiment_id)
    if other_id is not None:
        return compare(current, await experiment_results(context, other_id))
    if baseline is None:
        raise NotFoundError("name a baseline or another experiment to compare with")
    _, before = await baseline_results(context, baseline)
    return compare(current, before)


async def calibration_statuses(context: ServiceContext) -> dict[str, CalibrationStatus]:
    """The latest calibration of each judge, keyed name@version."""
    latest = (
        select(JudgeCalibration.judge_id, func.max(JudgeCalibration.created_at).label("at"))
        .where(JudgeCalibration.project_id == context.project())
        .group_by(JudgeCalibration.judge_id)
        .subquery()
    )
    rows = await context.session.execute(
        select(JudgeRow.name, JudgeRow.version, JudgeCalibration.status)
        .join(JudgeCalibration, JudgeCalibration.judge_id == JudgeRow.id)
        .join(latest, (latest.c.judge_id == JudgeCalibration.judge_id) & (latest.c.at == JudgeCalibration.created_at))
    )
    return {f"{name}@{version}": CalibrationStatus(status) for name, version, status in rows.all()}


async def create_gate(context: ServiceContext, definition: GateDefinition) -> QualityGate:
    context.require(Scope.GATES_MANAGE)
    latest = await context.session.scalar(
        select(func.coalesce(func.max(QualityGate.version), 0)).where(
            QualityGate.project_id == context.project(), QualityGate.name == definition.name
        )
    )
    gate = QualityGate(
        organization_id=context.organization_id,
        project_id=context.project(),
        name=definition.name,
        version=(latest or 0) + 1,
        definition=definition.model_dump(mode="json"),
        created_by=context.actor,
    )
    context.session.add(gate)
    await context.session.flush()
    context.audit("gate.created", "quality_gate", gate.id, name=definition.name, version=gate.version)
    return gate


async def run_gate(context: ServiceContext, gate_id: uuid.UUID, data: GateEvaluationInput) -> GateEvaluation:
    context.require(Scope.GATES_EVALUATE)
    gate = await get_owned(context, QualityGate, gate_id, "quality gate")
    experiment = await get_owned(context, Experiment, data.experiment_id, "experiment")
    require_finished(experiment)
    current = await load_result_set(context.session, experiment)
    baseline_row, baseline = (await baseline_results(context, data.baseline)) if data.baseline else (None, None)
    report = evaluate_gate(
        GateDefinition.model_validate(gate.definition), current, baseline, await calibration_statuses(context)
    )
    evaluation = GateEvaluation(
        organization_id=context.organization_id,
        project_id=context.project(),
        gate_id=gate.id,
        experiment_id=experiment.id,
        baseline_id=baseline_row.id if baseline_row else None,
        outcome=report.outcome.value,
        report=report.model_dump(mode="json"),
        created_by=context.actor,
    )
    context.session.add(evaluation)
    await context.session.flush()
    context.audit("gate.evaluated", "gate_evaluation", evaluation.id, outcome=report.outcome.value)
    return evaluation


async def experiment_report(
    context: ServiceContext, experiment_id: uuid.UUID, baseline: str | None, gate_evaluation_id: uuid.UUID | None
) -> tuple[Report, ResultSet]:
    results = await experiment_results(context, experiment_id)
    comparison = None
    if baseline is not None:
        _, before = await baseline_results(context, baseline)
        comparison = compare(results, before)
    gate = None
    if gate_evaluation_id is not None:
        evaluation = await get_owned(context, GateEvaluation, gate_evaluation_id, "gate evaluation")
        gate = GateReport.model_validate(evaluation.report)
    return build_report(results, comparison, gate, await calibration_statuses(context)), results


async def add_review(context: ServiceContext, result_id: uuid.UUID, data: ReviewInput) -> HumanReview:
    context.require(Scope.REVIEWS_WRITE)
    result = await context.session.get(EvaluationResultRow, result_id)
    if result is None:
        raise NotFoundError("result not found")
    await get_owned(context, Experiment, result.experiment_id, "result")
    review = HumanReview(
        organization_id=context.organization_id, result_id=result.id, reviewer=context.actor, **data.model_dump()
    )
    context.session.add(review)
    await context.session.flush()
    context.audit("review.added", "result", result.id, disagrees=data.disagrees_with_evaluator)
    return review


async def list_reviews(context: ServiceContext, result_id: uuid.UUID) -> list[HumanReview]:
    result = await context.session.get(EvaluationResultRow, result_id)
    if result is None:
        raise NotFoundError("result not found")
    await get_owned(context, Experiment, result.experiment_id, "result")
    query = select(HumanReview).where(HumanReview.result_id == result.id).order_by(HumanReview.created_at)
    return list(await context.session.scalars(query))
