"""Creates an organization with its first project and a project admin API key, before anyone can sign in."""

import uuid
from dataclasses import dataclass

from evalops.application.context import ServiceContext
from evalops.application.projects import ApiKeyInput, ProjectInput, create_api_key, create_project
from evalops.domain.access import OWNER_SCOPES
from evalops.infrastructure.database.models import Organization
from evalops.infrastructure.database.session import Database
from evalops.security.principal import Principal


@dataclass(frozen=True)
class Bootstrapped:
    organization_id: uuid.UUID
    project_id: uuid.UUID
    api_key: str


async def create_organization(database: Database, name: str, slug: str, project: str) -> Bootstrapped:
    organization_id = uuid.uuid4()
    principal = Principal(subject="bootstrap", organization_id=organization_id, owner=True)
    async with database.tenant_session(organization_id) as session:
        session.add(Organization(id=organization_id, name=name))
        await session.flush()
        context = ServiceContext(principal=principal, session=session, scopes=OWNER_SCOPES)
        created = await create_project(context, ProjectInput(slug=slug, name=project))
        _, plaintext = await create_api_key(context, ApiKeyInput(name="bootstrap", scopes=sorted(OWNER_SCOPES)))
    return Bootstrapped(organization_id, created.id, plaintext)
