"""Baselines, quality gates, gate evaluations and human reviews."""

import uuid

from fastapi import APIRouter, status

from evalops.api.dependencies import ProjectContext
from evalops.api.views import BaselineView, GateEvaluationView, GateView, ReviewView
from evalops.application import quality
from evalops.application.catalog import list_rows
from evalops.application.context import get_owned
from evalops.domain.gates import GateDefinition
from evalops.infrastructure.database.models import Baseline, GateEvaluation, QualityGate

router = APIRouter(prefix="/projects/{project_id}")


@router.post("/baselines", status_code=status.HTTP_201_CREATED)
async def set_baseline(data: quality.BaselineInput, context: ProjectContext) -> BaselineView:
    return BaselineView.model_validate(await quality.set_baseline(context, data))


@router.get("/baselines")
async def list_baselines(context: ProjectContext) -> list[BaselineView]:
    return [BaselineView.model_validate(row) for row in await list_rows(context, Baseline)]


@router.post("/quality-gates", status_code=status.HTTP_201_CREATED)
async def create_gate(definition: GateDefinition, context: ProjectContext) -> GateView:
    return GateView.model_validate(await quality.create_gate(context, definition))


@router.get("/quality-gates")
async def list_gates(context: ProjectContext) -> list[GateView]:
    return [GateView.model_validate(row) for row in await list_rows(context, QualityGate)]


@router.post("/quality-gates/{gate_id}/evaluate", status_code=status.HTTP_201_CREATED)
async def evaluate_gate(
    gate_id: uuid.UUID, data: quality.GateEvaluationInput, context: ProjectContext
) -> GateEvaluationView:
    return GateEvaluationView.model_validate(await quality.run_gate(context, gate_id, data))


@router.get("/gate-evaluations/{evaluation_id}")
async def get_gate_evaluation(evaluation_id: uuid.UUID, context: ProjectContext) -> GateEvaluationView:
    evaluation = await get_owned(context, GateEvaluation, evaluation_id, "gate evaluation")
    return GateEvaluationView.model_validate(evaluation)


@router.post("/results/{result_id}/reviews", status_code=status.HTTP_201_CREATED)
async def add_review(result_id: uuid.UUID, data: quality.ReviewInput, context: ProjectContext) -> ReviewView:
    return ReviewView.model_validate(await quality.add_review(context, result_id, data))


@router.get("/results/{result_id}/reviews")
async def list_reviews(result_id: uuid.UUID, context: ProjectContext) -> list[ReviewView]:
    return [ReviewView.model_validate(row) for row in await quality.list_reviews(context, result_id)]
