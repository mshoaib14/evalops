"""Datasets and versions. Import and export use JSON Lines, one case per line."""

import uuid

from fastapi import APIRouter, Request, status
from fastapi.responses import PlainTextResponse

from evalops.api.dependencies import ProjectContext
from evalops.api.views import DatasetVersionView, DatasetView
from evalops.application import datasets
from evalops.local.datasets import parse_jsonl

router = APIRouter(prefix="/projects/{project_id}/datasets")
JSONL = "application/x-ndjson"


@router.post("", status_code=status.HTTP_201_CREATED)
async def create_dataset(data: datasets.DatasetInput, context: ProjectContext) -> DatasetView:
    return DatasetView.model_validate(await datasets.create_dataset(context, data))


@router.get("")
async def list_datasets(context: ProjectContext) -> list[DatasetView]:
    return [DatasetView.model_validate(row) for row in await datasets.list_datasets(context)]


@router.post("/{dataset_id}/versions", status_code=status.HTTP_201_CREATED)
async def create_version(
    dataset_id: uuid.UUID, data: datasets.VersionInput, context: ProjectContext
) -> DatasetVersionView:
    return DatasetVersionView.model_validate(await datasets.create_version(context, dataset_id, data))


@router.post(
    "/{dataset_id}/versions/import",
    status_code=status.HTTP_201_CREATED,
    openapi_extra={"requestBody": {"content": {JSONL: {"schema": {"type": "string"}}}}},
)
async def import_version(dataset_id: uuid.UUID, request: Request, context: ProjectContext) -> DatasetVersionView:
    cases = parse_jsonl((await request.body()).decode("utf-8"))
    version = await datasets.create_version(context, dataset_id, datasets.VersionInput(cases=cases))
    return DatasetVersionView.model_validate(version)


@router.get("/{dataset_id}/versions")
async def list_versions(dataset_id: uuid.UUID, context: ProjectContext) -> list[DatasetVersionView]:
    return [DatasetVersionView.model_validate(row) for row in await datasets.list_versions(context, dataset_id)]


@router.get("/versions/{version_id}/export", response_class=PlainTextResponse)
async def export_version(version_id: uuid.UUID, context: ProjectContext) -> PlainTextResponse:
    cases = await datasets.export_version(context, version_id)
    body = "".join(case.model_dump_json() + "\n" for case in cases)
    return PlainTextResponse(body, media_type=JSONL)


@router.post("/versions/{version_id}/purge")
async def purge_version(version_id: uuid.UUID, context: ProjectContext) -> DatasetVersionView:
    return DatasetVersionView.model_validate(await datasets.purge_version(context, version_id))
