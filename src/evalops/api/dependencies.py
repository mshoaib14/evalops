"""Request dependencies: the caller, the tenant transaction, the project scope."""

import uuid
from collections.abc import AsyncIterator
from dataclasses import dataclass
from typing import Annotated

from fastapi import Depends, Header, Query, Request

from evalops.application.authentication import authenticate
from evalops.application.context import ServiceContext, enter_project
from evalops.core.config import Settings
from evalops.infrastructure.database.session import Database
from evalops.security.principal import Principal
from evalops.security.tokens import TokenVerifier, parse_bearer

MAX_PAGE = 200


@dataclass
class Services:
    database: Database
    settings: Settings
    verifier: TokenVerifier | None


def services(request: Request) -> Services:
    found: Services = request.app.state.services
    return found


ServicesDep = Annotated[Services, Depends(services)]


async def principal(services: ServicesDep, authorization: Annotated[str | None, Header()] = None) -> Principal:
    return await authenticate(services.database, services.verifier, parse_bearer(authorization))


PrincipalDep = Annotated[Principal, Depends(principal)]


async def organization_context(services: ServicesDep, caller: PrincipalDep) -> AsyncIterator[ServiceContext]:
    async with services.database.tenant_session(caller.organization_id) as session:
        yield ServiceContext(principal=caller, session=session)


OrganizationContext = Annotated[ServiceContext, Depends(organization_context)]


async def project_context(project_id: uuid.UUID, context: OrganizationContext) -> ServiceContext:
    return await enter_project(context, project_id)


ProjectContext = Annotated[ServiceContext, Depends(project_context)]
Limit = Annotated[int, Query(ge=1, le=MAX_PAGE)]
Offset = Annotated[int, Query(ge=0)]
