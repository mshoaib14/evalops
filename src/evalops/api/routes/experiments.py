"""Experiments, their runs, results, reports and comparisons."""

import uuid
from typing import Annotated, Literal

from fastapi import APIRouter, Header, Query, Response, status
from fastapi.responses import PlainTextResponse

from evalops.api.dependencies import Limit, Offset, ProjectContext
from evalops.api.views import ExperimentView, RunView, StoredResultView
from evalops.application import experiments, quality
from evalops.application.context import get_owned
from evalops.evaluation.compare import Comparison
from evalops.evaluation.results import ResultSet
from evalops.infrastructure.database.models import Experiment
from evalops.reporting.render import RENDERERS, to_csv

router = APIRouter(prefix="/projects/{project_id}/experiments")
MEDIA_TYPES = {"json": "application/json", "markdown": "text/markdown", "html": "text/html", "csv": "text/csv"}


async def _view(context: ProjectContext, experiment: Experiment) -> ExperimentView:
    view = ExperimentView.model_validate(experiment)
    view.runs = await experiments.run_counts(context.session, experiment.id)
    return view


@router.post("", status_code=status.HTTP_201_CREATED)
async def create_experiment(
    data: experiments.ExperimentInput,
    context: ProjectContext,
    response: Response,
    idempotency_key: Annotated[str | None, Header(min_length=8, max_length=128)] = None,
) -> ExperimentView:
    if idempotency_key and not data.idempotency_key:
        data = data.model_copy(update={"idempotency_key": idempotency_key})
    experiment, created = await experiments.create_experiment(context, data)
    if not created:
        response.status_code = status.HTTP_200_OK
    return await _view(context, experiment)


@router.get("")
async def list_experiments(context: ProjectContext, limit: Limit = 50, offset: Offset = 0) -> list[ExperimentView]:
    return [await _view(context, row) for row in await experiments.list_experiments(context, limit, offset)]


@router.get("/{experiment_id}")
async def get_experiment(experiment_id: uuid.UUID, context: ProjectContext) -> ExperimentView:
    return await _view(context, await get_owned(context, Experiment, experiment_id, "experiment"))


@router.post("/{experiment_id}/cancel")
async def cancel_experiment(experiment_id: uuid.UUID, context: ProjectContext) -> ExperimentView:
    return await _view(context, await experiments.cancel_experiment(context, experiment_id))


@router.get("/{experiment_id}/runs")
async def list_runs(
    experiment_id: uuid.UUID, context: ProjectContext, limit: Limit = 50, offset: Offset = 0
) -> list[RunView]:
    return [RunView.model_validate(row) for row in await experiments.list_runs(context, experiment_id, limit, offset)]


@router.get("/{experiment_id}/runs/{run_id}/results")
async def run_results(experiment_id: uuid.UUID, run_id: uuid.UUID, context: ProjectContext) -> list[StoredResultView]:
    rows = await experiments.run_results(context, experiment_id, run_id)
    return [StoredResultView.model_validate(row) for row in rows]


@router.get("/{experiment_id}/results")
async def results(experiment_id: uuid.UUID, context: ProjectContext) -> ResultSet:
    return await experiments.experiment_results(context, experiment_id)


@router.get("/{experiment_id}/compare")
async def compare(
    experiment_id: uuid.UUID,
    context: ProjectContext,
    baseline: str | None = None,
    other: uuid.UUID | None = None,
) -> Comparison:
    return await quality.compare_experiments(context, experiment_id, baseline, other)


@router.get("/{experiment_id}/report", response_class=PlainTextResponse)
async def report(
    experiment_id: uuid.UUID,
    context: ProjectContext,
    output: Annotated[Literal["json", "markdown", "html", "csv"], Query(alias="format")] = "markdown",
    baseline: str | None = None,
    gate_evaluation: uuid.UUID | None = None,
) -> PlainTextResponse:
    built, result_set = await quality.experiment_report(context, experiment_id, baseline, gate_evaluation)
    body = to_csv(result_set) if output == "csv" else RENDERERS[output](built)
    return PlainTextResponse(body, media_type=MEDIA_TYPES[output])
