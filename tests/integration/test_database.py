"""Guarantees the database holds by itself, whatever the application code does."""

import uuid

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from evalops.infrastructure.database.session import Database
from tests.integration.conftest import Tenant, ready_experiment_inputs

TENANT_TABLES = (
    "projects",
    "api_keys",
    "datasets",
    "dataset_versions",
    "evaluation_cases",
    "case_payloads",
    "integrations",
    "suites",
    "audit_events",
)


async def rows_of(database: Database, viewer: str, owner: str, table: str) -> int:
    """How many of ``owner``'s rows a session for ``viewer`` can see."""
    async with database.tenant_session(uuid.UUID(viewer)) as session:
        query = text(f"SELECT count(*) FROM {table} WHERE organization_id = :owner")
        return int(await session.scalar(query, {"owner": owner}) or 0)


@pytest.mark.parametrize("table", TENANT_TABLES)
async def test_row_security_hides_other_organizations(
    app_db: Database, tenant: Tenant, other_tenant: Tenant, table: str
) -> None:
    await ready_experiment_inputs(tenant)
    assert await rows_of(app_db, tenant.organization_id, tenant.organization_id, table) > 0
    assert await rows_of(app_db, other_tenant.organization_id, tenant.organization_id, table) == 0
    async with app_db.system_session() as session:
        assert await session.scalar(text(f"SELECT count(*) FROM {table}")) == 0


async def test_writing_into_another_organization_is_refused(
    app_db: Database, tenant: Tenant, other_tenant: Tenant
) -> None:
    with pytest.raises(DBAPIError, match="row-level security"):
        async with app_db.tenant_session(uuid.UUID(tenant.organization_id)) as session:
            await session.execute(
                text(
                    "INSERT INTO datasets (id, organization_id, project_id, name, created_by, created_at) "
                    "VALUES (:id, :org, :project, 'x', 't', now())"
                ),
                {"id": uuid.uuid4(), "org": other_tenant.organization_id, "project": other_tenant.project_id},
            )


@pytest.mark.parametrize(
    "statement",
    [
        "UPDATE evaluation_cases SET labels = '{}'",
        "DELETE FROM evaluation_cases",
        "UPDATE audit_events SET action = 'x'",
        "DELETE FROM audit_events",
    ],
)
async def test_stored_cases_and_audit_events_are_immutable(app_db: Database, tenant: Tenant, statement: str) -> None:
    await ready_experiment_inputs(tenant)
    with pytest.raises(DBAPIError):
        async with app_db.tenant_session(uuid.UUID(tenant.organization_id)) as session:
            await session.execute(text(statement))


async def test_the_api_role_cannot_schedule_runs(app_db: Database) -> None:
    with pytest.raises(DBAPIError, match="permission denied"):
        async with app_db.system_session() as session:
            await session.execute(text("SELECT * FROM claim_runs('api', 1, 60)"))


async def test_runtime_roles_cannot_bypass_row_security(app_db: Database, worker_db: Database) -> None:
    for database in (app_db, worker_db):
        async with database.system_session() as session:
            flags = (
                await session.execute(text("SELECT rolsuper, rolbypassrls FROM pg_roles WHERE rolname = current_user"))
            ).one()
        assert tuple(flags) == (False, False)
