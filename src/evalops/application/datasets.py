"""Datasets and their immutable, content-addressed versions."""

import uuid
from datetime import UTC, datetime
from typing import Self

from pydantic import BaseModel, Field, model_validator
from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError

from evalops.application.context import ServiceContext, get_owned
from evalops.core.constants import LIMITS
from evalops.core.errors import ConflictError, InvalidInputError
from evalops.domain.access import Scope
from evalops.domain.datasets import EvaluationCase, case_checksum, dataset_checksum
from evalops.infrastructure.database.models import CasePayload, Dataset, DatasetVersion, EvaluationCaseRow


class DatasetInput(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=4000)


class VersionChanges(BaseModel):
    upsert: list[EvaluationCase] = Field(default_factory=list)
    remove: list[str] = Field(default_factory=list)


class VersionInput(BaseModel):
    """Either the full list of cases, or a parent version and the changes to it."""

    cases: list[EvaluationCase] | None = Field(default=None, max_length=LIMITS.max_cases_per_import)
    parent_version_id: uuid.UUID | None = None
    changes: VersionChanges | None = None
    notes: str | None = Field(default=None, max_length=4000)

    @model_validator(mode="after")
    def _one_source(self) -> Self:
        full = self.cases is not None
        derived = self.parent_version_id is not None and self.changes is not None
        if full == derived:
            raise ValueError("give either cases, or parent_version_id with changes")
        return self


async def create_dataset(context: ServiceContext, data: DatasetInput) -> Dataset:
    context.require(Scope.DATASETS_WRITE)
    dataset = Dataset(
        organization_id=context.organization_id,
        project_id=context.project(),
        created_by=context.actor,
        **data.model_dump(),
    )
    context.session.add(dataset)
    try:
        await context.session.flush()
    except IntegrityError as exc:
        raise ConflictError(f"a dataset named '{data.name}' exists") from exc
    context.audit("dataset.created", "dataset", dataset.id, name=data.name)
    return dataset


async def list_datasets(context: ServiceContext) -> list[Dataset]:
    query = select(Dataset).where(Dataset.project_id == context.project()).order_by(Dataset.name)
    return list(await context.session.scalars(query))


async def version_cases(context: ServiceContext, version: DatasetVersion) -> list[EvaluationCase]:
    if version.purged_at is not None:
        raise ConflictError("this dataset version was purged; its case content is gone")
    rows = await context.session.execute(
        select(CasePayload.payload)
        .join(EvaluationCaseRow, EvaluationCaseRow.id == CasePayload.case_id)
        .where(EvaluationCaseRow.version_id == version.id)
        .order_by(EvaluationCaseRow.position)
    )
    return [EvaluationCase.model_validate(payload) for (payload,) in rows]


async def _derived_cases(
    context: ServiceContext, dataset: Dataset, parent_id: uuid.UUID, changes: VersionChanges
) -> list[EvaluationCase]:
    parent = await get_owned(context, DatasetVersion, parent_id, "parent version")
    if parent.dataset_id != dataset.id:
        raise InvalidInputError("the parent version belongs to another dataset")
    cases = {case.case_key: case for case in await version_cases(context, parent)}
    unknown = sorted(set(changes.remove) - cases.keys())
    if unknown:
        raise InvalidInputError(f"cannot remove cases that are not in the parent: {unknown[:10]}")
    for key in changes.remove:
        del cases[key]
    cases.update({case.case_key: case for case in changes.upsert})
    return list(cases.values())


def _check_cases(cases: list[EvaluationCase]) -> None:
    if not cases:
        raise InvalidInputError("a version needs at least one case")
    if len(cases) > LIMITS.max_cases_per_import:
        raise InvalidInputError(f"{len(cases)} cases, above the {LIMITS.max_cases_per_import} limit")
    keys = [case.case_key for case in cases]
    if len(keys) != len(set(keys)):
        raise InvalidInputError("case keys must be unique within a version")


async def create_version(context: ServiceContext, dataset_id: uuid.UUID, data: VersionInput) -> DatasetVersion:
    context.require(Scope.DATASETS_WRITE)
    dataset = await get_owned(context, Dataset, dataset_id, "dataset")
    if data.cases is not None:
        cases = data.cases
    elif data.parent_version_id is not None and data.changes is not None:
        cases = await _derived_cases(context, dataset, data.parent_version_id, data.changes)
    else:
        raise InvalidInputError("give either cases, or parent_version_id with changes")
    _check_cases(cases)
    number = await context.session.scalar(
        select(func.coalesce(func.max(DatasetVersion.number), 0)).where(DatasetVersion.dataset_id == dataset.id)
    )
    version = DatasetVersion(
        organization_id=context.organization_id,
        project_id=context.project(),
        dataset_id=dataset.id,
        number=(number or 0) + 1,
        parent_id=data.parent_version_id,
        checksum=dataset_checksum(cases),
        case_count=len(cases),
        notes=data.notes,
        created_by=context.actor,
    )
    context.session.add(version)
    await context.session.flush()
    try:
        await _add_cases(context, version, cases)
        await context.session.flush()
    except IntegrityError as exc:
        raise ConflictError("another version was created at the same time; retry") from exc
    context.audit("dataset_version.created", "dataset_version", version.id, cases=len(cases))
    return version


async def _add_cases(context: ServiceContext, version: DatasetVersion, cases: list[EvaluationCase]) -> None:
    rows = [
        EvaluationCaseRow(
            id=uuid.uuid4(),
            organization_id=context.organization_id,
            version_id=version.id,
            case_key=case.case_key,
            position=position,
            checksum=case_checksum(case),
            origin=case.origin,
            labels=case.labels,
        )
        for position, case in enumerate(cases)
    ]
    context.session.add_all(rows)
    # Payloads reference their case rows, so the cases are written first.
    await context.session.flush()
    context.session.add_all(
        CasePayload(case_id=row.id, organization_id=context.organization_id, payload=case.model_dump(mode="json"))
        for row, case in zip(rows, cases, strict=True)
    )


async def list_versions(context: ServiceContext, dataset_id: uuid.UUID) -> list[DatasetVersion]:
    dataset = await get_owned(context, Dataset, dataset_id, "dataset")
    query = select(DatasetVersion).where(DatasetVersion.dataset_id == dataset.id).order_by(DatasetVersion.number)
    return list(await context.session.scalars(query))


async def export_version(context: ServiceContext, version_id: uuid.UUID) -> list[EvaluationCase]:
    context.require(Scope.DATASETS_EXPORT)
    version = await get_owned(context, DatasetVersion, version_id, "dataset version")
    context.audit("dataset_version.exported", "dataset_version", version.id)
    return await version_cases(context, version)


async def purge_version(context: ServiceContext, version_id: uuid.UUID) -> DatasetVersion:
    """Deletes case content (for example after a deletion request). Metadata, checksums and results stay."""
    context.require(Scope.DATASETS_WRITE)
    version = await get_owned(context, DatasetVersion, version_id, "dataset version")
    if version.purged_at is None:
        case_ids = select(EvaluationCaseRow.id).where(EvaluationCaseRow.version_id == version.id)
        await context.session.execute(delete(CasePayload).where(CasePayload.case_id.in_(case_ids)))
        version.purged_at = datetime.now(UTC)
        context.audit("dataset_version.purged", "dataset_version", version.id)
    return version
