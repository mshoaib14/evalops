"""Projects, members and API keys."""

import uuid
from datetime import UTC, datetime

from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from evalops.application.context import ServiceContext, get_owned
from evalops.core.errors import AccessDeniedError, ConflictError, NotFoundError
from evalops.domain.access import Role, Scope
from evalops.infrastructure.database.models import ApiKey, Project, ProjectMember
from evalops.security.access import grantable_scopes
from evalops.security.api_keys import issue_key

SLUG_PATTERN = r"^[a-z0-9][a-z0-9-]{1,79}$"


class ProjectInput(BaseModel):
    slug: str = Field(pattern=SLUG_PATTERN)
    name: str = Field(min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=4000)


class MemberInput(BaseModel):
    subject: str = Field(min_length=1, max_length=200)
    role: Role


class ApiKeyInput(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    scopes: list[Scope] = Field(min_length=1)
    expires_at: datetime | None = None


async def create_project(context: ServiceContext, data: ProjectInput) -> Project:
    if not context.principal.owner:
        raise AccessDeniedError("only organization owners create projects")
    project = Project(organization_id=context.organization_id, created_by=context.actor, **data.model_dump())
    context.session.add(project)
    try:
        await context.session.flush()
    except IntegrityError as exc:
        raise ConflictError(f"a project with slug '{data.slug}' exists") from exc
    context.project_id = project.id
    context.audit("project.created", "project", project.id, slug=data.slug)
    return project


async def list_projects(context: ServiceContext) -> list[Project]:
    query = select(Project).order_by(Project.created_at)
    principal = context.principal
    if principal.kind == "api_key":
        query = query.where(Project.id == principal.key_project_id)
    elif not principal.owner:
        members = select(ProjectMember.project_id).where(ProjectMember.subject == principal.subject)
        query = query.where(Project.id.in_(members))
    return list(await context.session.scalars(query))


async def put_member(context: ServiceContext, data: MemberInput) -> ProjectMember:
    context.require(Scope.PROJECTS_MANAGE)
    project_id = context.project()
    member = await context.session.scalar(
        select(ProjectMember).where(ProjectMember.project_id == project_id, ProjectMember.subject == data.subject)
    )
    if member is None:
        member = ProjectMember(
            organization_id=context.organization_id, project_id=project_id, subject=data.subject, role=data.role
        )
        context.session.add(member)
    else:
        member.role = data.role
    await context.session.flush()
    context.audit("member.set", "member", member.id, subject=data.subject, role=data.role.value)
    return member


async def remove_member(context: ServiceContext, subject: str) -> None:
    context.require(Scope.PROJECTS_MANAGE)
    member = await context.session.scalar(
        select(ProjectMember).where(ProjectMember.project_id == context.project(), ProjectMember.subject == subject)
    )
    if member is None:
        raise NotFoundError("member not found")
    await context.session.delete(member)
    context.audit("member.removed", "member", member.id, subject=subject)


async def list_members(context: ServiceContext) -> list[ProjectMember]:
    query = select(ProjectMember).where(ProjectMember.project_id == context.project()).order_by(ProjectMember.subject)
    return list(await context.session.scalars(query))


async def create_api_key(context: ServiceContext, data: ApiKeyInput) -> tuple[ApiKey, str]:
    """Returns the key row and the plaintext key, which is shown once and never stored."""
    context.require(Scope.KEYS_MANAGE)
    scopes = grantable_scopes(context.scopes, frozenset(data.scopes))
    issued = issue_key()
    key = ApiKey(
        organization_id=context.organization_id,
        project_id=context.project(),
        name=data.name,
        key_prefix=issued.lookup,
        key_hash=issued.digest,
        scopes=sorted(scope.value for scope in scopes),
        created_by=context.actor,
        expires_at=data.expires_at,
    )
    context.session.add(key)
    await context.session.flush()
    context.audit("api_key.created", "api_key", key.id, name=data.name, scopes=key.scopes)
    return key, issued.plaintext


async def list_api_keys(context: ServiceContext) -> list[ApiKey]:
    context.require(Scope.KEYS_MANAGE)
    query = select(ApiKey).where(ApiKey.project_id == context.project()).order_by(ApiKey.created_at)
    return list(await context.session.scalars(query))


async def revoke_api_key(context: ServiceContext, key_id: uuid.UUID) -> ApiKey:
    context.require(Scope.KEYS_MANAGE)
    key = await get_owned(context, ApiKey, key_id, "API key")
    if key.revoked_at is None:
        key.revoked_at = datetime.now(UTC)
        context.audit("api_key.revoked", "api_key", key.id)
    return key
