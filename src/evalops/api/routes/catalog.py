"""Evaluators, integrations, judges and suites."""

import uuid

from fastapi import APIRouter, status

from evalops.api.dependencies import PrincipalDep, ProjectContext, ServicesDep
from evalops.api.views import EvaluatorInfo, IntegrationView, JudgeView, SuiteView
from evalops.application import catalog
from evalops.evaluation.calibration import CalibrationReport
from evalops.evaluation.engine.registry import catalog as evaluator_catalog
from evalops.evaluation.judges.config import JudgeConfig
from evalops.infrastructure.database.models import Integration, JudgeRow, Suite

router = APIRouter()
PROJECT = "/projects/{project_id}"


@router.get("/evaluators")
async def list_evaluators(_: PrincipalDep) -> list[EvaluatorInfo]:
    return [
        EvaluatorInfo(
            name=e.name,
            version=e.version,
            kind=e.kind.value,
            metrics=list(e.metrics),
            requires=sorted(field.value for field in e.requires),
            description=e.description,
            config_schema=e.config_model.model_json_schema(),
        )
        for e in evaluator_catalog()
    ]


@router.post(f"{PROJECT}/integrations", status_code=status.HTTP_201_CREATED)
async def create_integration(
    data: catalog.IntegrationInput, context: ProjectContext, services: ServicesDep
) -> IntegrationView:
    return IntegrationView.model_validate(await catalog.create_integration(context, data, services.settings))


@router.get(f"{PROJECT}/integrations")
async def list_integrations(context: ProjectContext) -> list[IntegrationView]:
    return [IntegrationView.model_validate(row) for row in await catalog.list_rows(context, Integration)]


@router.post(f"{PROJECT}/judges", status_code=status.HTTP_201_CREATED)
async def create_judge(config: JudgeConfig, context: ProjectContext, services: ServicesDep) -> JudgeView:
    return JudgeView.model_validate(await catalog.create_judge(context, config, services.settings))


@router.get(f"{PROJECT}/judges")
async def list_judges(context: ProjectContext) -> list[JudgeView]:
    return [JudgeView.model_validate(row) for row in await catalog.list_rows(context, JudgeRow)]


@router.post(f"{PROJECT}/judges/{{judge_id}}/calibrations", status_code=status.HTTP_201_CREATED)
async def calibrate_judge(
    judge_id: uuid.UUID, data: catalog.CalibrationInput, context: ProjectContext
) -> CalibrationReport:
    return await catalog.calibrate_judge(context, judge_id, data)


@router.post(f"{PROJECT}/suites", status_code=status.HTTP_201_CREATED)
async def create_suite(data: catalog.SuiteInput, context: ProjectContext) -> SuiteView:
    return SuiteView.model_validate(await catalog.create_suite(context, data))


@router.get(f"{PROJECT}/suites")
async def list_suites(context: ProjectContext) -> list[SuiteView]:
    return [SuiteView.model_validate(row) for row in await catalog.list_rows(context, Suite)]
