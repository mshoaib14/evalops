"""What every service call carries: who is calling, the tenant transaction, and the project's granted scopes."""

import uuid
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from evalops.core.errors import NotFoundError
from evalops.core.logging import correlation_id_var
from evalops.core.redaction import redact
from evalops.domain.access import Role, Scope
from evalops.infrastructure.database.models import AuditEvent, Project, ProjectMember
from evalops.security.access import project_scopes, require_scope
from evalops.security.principal import Principal


@dataclass
class ServiceContext:
    principal: Principal
    session: AsyncSession
    scopes: frozenset[Scope] = field(default_factory=frozenset)
    project_id: uuid.UUID | None = None

    @property
    def organization_id(self) -> uuid.UUID:
        return self.principal.organization_id

    @property
    def actor(self) -> str:
        return self.principal.actor

    def require(self, scope: Scope) -> None:
        require_scope(self.scopes, scope)

    def project(self) -> uuid.UUID:
        if self.project_id is None:
            raise NotFoundError("project not found")
        return self.project_id

    def audit(self, action: str, target_type: str, target_id: object = None, **details: Any) -> None:
        self.session.add(
            AuditEvent(
                organization_id=self.organization_id,
                project_id=self.project_id,
                actor=self.actor,
                action=action,
                target_type=target_type,
                target_id=None if target_id is None else str(target_id),
                details=redact(details),
                correlation_id=correlation_id_var.get(),
            )
        )


async def enter_project(context: ServiceContext, project_id: uuid.UUID) -> ServiceContext:
    """Binds the context to one project and resolves the caller's scopes there."""
    project = await context.session.get(Project, project_id)
    if project is None:
        raise NotFoundError("project not found")
    role = await context.session.scalar(
        select(ProjectMember.role).where(
            ProjectMember.project_id == project_id, ProjectMember.subject == context.principal.subject
        )
    )
    granted = project_scopes(context.principal, project_id, Role(role) if role else None)
    require_scope(granted, Scope.PROJECTS_READ)
    context.project_id = project_id
    context.scopes = granted
    return context


async def get_owned[T](context: ServiceContext, model: type[T], identifier: uuid.UUID, label: str) -> T:
    """Loads a row of the current project. Rows of other projects read as not found."""
    row = await context.session.get(model, identifier)
    if row is None or getattr(row, "project_id", None) != context.project():
        raise NotFoundError(f"{label} not found")
    return row
