"""Projects, members, API keys, prices and the caller's identity."""

import uuid

from fastapi import APIRouter, status
from pydantic import BaseModel

from evalops.api.dependencies import OrganizationContext, PrincipalDep, ProjectContext
from evalops.api.views import ApiKeyCreated, ApiKeyView, MemberView, PriceView, ProjectView
from evalops.application import catalog, projects

router = APIRouter()


class MeView(BaseModel):
    subject: str
    organization_id: uuid.UUID
    kind: str
    owner: bool
    project_id: uuid.UUID | None
    scopes: list[str]


@router.get("/me")
async def me(caller: PrincipalDep) -> MeView:
    return MeView(
        subject=caller.subject,
        organization_id=caller.organization_id,
        kind=caller.kind,
        owner=caller.owner,
        project_id=caller.key_project_id,
        scopes=sorted(caller.key_scopes),
    )


@router.post("/projects", status_code=status.HTTP_201_CREATED)
async def create_project(data: projects.ProjectInput, context: OrganizationContext) -> ProjectView:
    return ProjectView.model_validate(await projects.create_project(context, data))


@router.get("/projects")
async def list_projects(context: OrganizationContext) -> list[ProjectView]:
    return [ProjectView.model_validate(row) for row in await projects.list_projects(context)]


@router.get("/projects/{project_id}")
async def get_project(project_id: uuid.UUID, context: ProjectContext) -> ProjectView:
    rows = await projects.list_projects(context)
    return ProjectView.model_validate(next(row for row in rows if row.id == project_id))


@router.put("/projects/{project_id}/members")
async def put_member(data: projects.MemberInput, context: ProjectContext) -> MemberView:
    return MemberView.model_validate(await projects.put_member(context, data))


@router.get("/projects/{project_id}/members")
async def list_members(context: ProjectContext) -> list[MemberView]:
    return [MemberView.model_validate(row) for row in await projects.list_members(context)]


@router.delete("/projects/{project_id}/members/{subject}", status_code=status.HTTP_204_NO_CONTENT)
async def remove_member(subject: str, context: ProjectContext) -> None:
    await projects.remove_member(context, subject)


@router.post("/projects/{project_id}/api-keys", status_code=status.HTTP_201_CREATED)
async def create_api_key(data: projects.ApiKeyInput, context: ProjectContext) -> ApiKeyCreated:
    key, plaintext = await projects.create_api_key(context, data)
    return ApiKeyCreated.model_validate({**ApiKeyView.model_validate(key).model_dump(), "key": plaintext})


@router.get("/projects/{project_id}/api-keys")
async def list_api_keys(context: ProjectContext) -> list[ApiKeyView]:
    return [ApiKeyView.model_validate(row) for row in await projects.list_api_keys(context)]


@router.delete("/projects/{project_id}/api-keys/{key_id}")
async def revoke_api_key(key_id: uuid.UUID, context: ProjectContext) -> ApiKeyView:
    return ApiKeyView.model_validate(await projects.revoke_api_key(context, key_id))


@router.put("/prices")
async def put_price(data: catalog.PriceInput, context: OrganizationContext) -> PriceView:
    return PriceView.model_validate(await catalog.put_price(context, data))


@router.get("/prices")
async def list_prices(context: OrganizationContext) -> list[PriceView]:
    table = await catalog.price_table(context)
    return [PriceView(model=m, input_per_million=p[0], output_per_million=p[1]) for m, p in sorted(table.items())]
