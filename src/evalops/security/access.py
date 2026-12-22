"""Project-level authorization. Every route names the scope it needs; this decides if the caller has it."""

from uuid import UUID

from evalops.core.errors import AccessDeniedError, NotFoundError
from evalops.domain.access import OWNER_SCOPES, ROLE_SCOPES, Role, Scope
from evalops.security.principal import Principal


def project_scopes(principal: Principal, project_id: UUID, role: Role | None) -> frozenset[Scope]:
    if principal.owner:
        return OWNER_SCOPES
    if principal.kind == "api_key":
        return principal.key_scopes if principal.key_project_id == project_id else frozenset()
    return ROLE_SCOPES[role] if role is not None else frozenset()


def require_scope(granted: frozenset[Scope], needed: Scope) -> None:
    """No access at all reads as 'not found', so project ids cannot be probed; partial access is 403."""
    if not granted:
        raise NotFoundError("project not found")
    if needed not in granted:
        raise AccessDeniedError(f"this action needs the '{needed}' scope")


def grantable_scopes(granted: frozenset[Scope], requested: frozenset[Scope]) -> frozenset[Scope]:
    """A caller can hand out only scopes it holds itself."""
    extra = requested - granted
    if extra:
        raise AccessDeniedError(f"cannot grant scopes you do not hold: {sorted(extra)}")
    return requested
