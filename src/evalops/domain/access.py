"""Roles and the scopes they grant. Organization owners hold every scope on every project."""

from enum import StrEnum


class Scope(StrEnum):
    PROJECTS_READ = "projects:read"
    PROJECTS_MANAGE = "projects:manage"
    DATASETS_WRITE = "datasets:write"
    DATASETS_EXPORT = "datasets:export"
    SUITES_WRITE = "suites:write"
    EXPERIMENTS_RUN = "experiments:run"
    BASELINES_MANAGE = "baselines:manage"
    GATES_MANAGE = "gates:manage"
    GATES_EVALUATE = "gates:evaluate"
    REVIEWS_WRITE = "reviews:write"
    TRACES_WRITE = "traces:write"
    KEYS_MANAGE = "keys:manage"
    AUDIT_READ = "audit:read"


class Role(StrEnum):
    PROJECT_ADMIN = "project_admin"
    ENGINEER = "engineer"
    REVIEWER = "reviewer"
    VIEWER = "viewer"


_S = Scope
ROLE_SCOPES: dict[Role, frozenset[Scope]] = {
    Role.VIEWER: frozenset({_S.PROJECTS_READ}),
    Role.REVIEWER: frozenset({_S.PROJECTS_READ, _S.REVIEWS_WRITE}),
    Role.ENGINEER: frozenset(
        {
            _S.PROJECTS_READ,
            _S.DATASETS_WRITE,
            _S.DATASETS_EXPORT,
            _S.SUITES_WRITE,
            _S.EXPERIMENTS_RUN,
            _S.GATES_EVALUATE,
            _S.TRACES_WRITE,
            _S.REVIEWS_WRITE,
        }
    ),
    Role.PROJECT_ADMIN: frozenset(Scope),
}

OWNER_SCOPES = frozenset(Scope)
