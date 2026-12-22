"""PostgreSQL fixtures. Migrations run once as the schema owner; tests connect as the runtime roles.

Every test makes its own organization, so tests never share rows and nothing
needs truncating (audit events refuse it anyway).
"""

import json
import os
import socket
import subprocess
import sys
from collections.abc import AsyncIterator
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit

import httpx
import pytest

from evalops.api.app import create_app
from evalops.api.dependencies import Services
from evalops.application.bootstrap import create_organization
from evalops.core.config import Settings
from evalops.infrastructure.database.session import Database

ROOT = Path(__file__).resolve().parents[2]
HOST = "localhost:5432/evalops_test"
OWNER_URL = os.environ.get("EVALOPS_TEST_OWNER_URL", f"postgresql+asyncpg://evalops_owner:evalops_owner@{HOST}")
APP_URL = os.environ.get("EVALOPS_TEST_APP_URL", f"postgresql+asyncpg://evalops_app:evalops_app@{HOST}")
WORKER_URL = os.environ.get("EVALOPS_TEST_WORKER_URL", f"postgresql+asyncpg://evalops_worker:evalops_worker@{HOST}")
PYTHON_TARGETS = ["examples.rag_regression.app:*", "tests.integration.applications:*"]


def pytest_collection_modifyitems(items: list[pytest.Item]) -> None:
    for item in items:
        if "integration" in item.nodeid:
            item.add_marker(pytest.mark.database)


def _reachable(url: str) -> bool:
    parts = urlsplit(url.replace("+asyncpg", ""))
    try:
        socket.create_connection((parts.hostname or "localhost", parts.port or 5432), timeout=1).close()
    except OSError:
        return False
    return True


def _alembic(*arguments: str) -> None:
    environment = {**os.environ, "EVALOPS_MIGRATION_DATABASE_URL": OWNER_URL}
    subprocess.run([sys.executable, "-m", "alembic", *arguments], cwd=ROOT, env=environment, check=True)


@pytest.fixture(scope="session")
def migrated() -> None:
    if not _reachable(OWNER_URL):
        pytest.skip("PostgreSQL is not reachable; set EVALOPS_TEST_*_URL")
    _alembic("downgrade", "base")
    _alembic("upgrade", "head")


@pytest.fixture(scope="session")
def settings() -> Settings:
    return Settings(
        environment="test",
        database_url=APP_URL,
        allowed_python_targets=PYTHON_TARGETS,
        worker_lease_seconds=30,
        worker_poll_seconds=0.1,
    )


@pytest.fixture(scope="session")
async def app_db(migrated: None) -> AsyncIterator[Database]:
    database = Database(APP_URL, pool_size=5)
    yield database
    await database.dispose()


@pytest.fixture(scope="session")
async def worker_db(migrated: None) -> AsyncIterator[Database]:
    database = Database(WORKER_URL, pool_size=10)
    yield database
    await database.dispose()


@pytest.fixture(scope="session")
async def api(app_db: Database, settings: Settings) -> AsyncIterator[httpx.AsyncClient]:
    app = create_app(Services(app_db, settings, None))
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://evalops.test/api/v1"
    ) as client:
        yield client


@dataclass
class Tenant:
    organization_id: str
    project_id: str
    key: str
    client: httpx.AsyncClient

    @property
    def headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self.key}"}

    def path(self, suffix: str = "") -> str:
        return f"/projects/{self.project_id}{suffix}"

    async def post(self, suffix: str, body: object, headers: dict[str, str] | None = None) -> httpx.Response:
        return await self.client.post(self.path(suffix), json=body, headers={**self.headers, **(headers or {})})

    async def get(self, suffix: str, params: dict[str, str] | None = None) -> httpx.Response:
        return await self.client.get(self.path(suffix), headers=self.headers, params=params)

    async def key_with(self, *scopes: str) -> str:
        response = await self.post("/api-keys", {"name": "limited", "scopes": list(scopes)})
        assert response.status_code == 201, response.text
        return str(response.json()["key"])


async def new_tenant(app_db: Database, api: httpx.AsyncClient, name: str = "Tidewater") -> Tenant:
    created = await create_organization(app_db, name, "help-centre", "Help centre")
    return Tenant(str(created.organization_id), str(created.project_id), created.api_key, api)


@pytest.fixture
async def tenant(app_db: Database, api: httpx.AsyncClient) -> Tenant:
    return await new_tenant(app_db, api)


@pytest.fixture
async def other_tenant(app_db: Database, api: httpx.AsyncClient) -> Tenant:
    return await new_tenant(app_db, api, "Northwind")


def cases_jsonl(count: int = 3) -> str:
    rows = (ROOT / "examples" / "rag_regression" / "cases.jsonl").read_text().splitlines()[:count]
    return "\n".join(rows) + "\n"


async def ready_experiment_inputs(
    tenant: Tenant, target: str = "examples.rag_regression.app:answer_v2", count: int = 3
) -> dict[str, str]:
    dataset = (await tenant.post("/datasets", {"name": "questions"})).json()
    version = await tenant.client.post(
        tenant.path(f"/datasets/{dataset['id']}/versions/import"),
        content=cases_jsonl(count),
        headers={**tenant.headers, "Content-Type": "application/x-ndjson"},
    )
    assert version.status_code == 201, version.text
    suite = await tenant.post(
        "/suites", {"name": "retrieval", "evaluators": [{"name": "rag.retrieval", "config": {"k": 3}}]}
    )
    assert suite.status_code == 201, suite.text
    integration = await tenant.post("/integrations", {"name": target, "kind": "python", "config": {"target": target}})
    assert integration.status_code == 201, integration.text
    return {
        "name": "run",
        "suite_id": suite.json()["id"],
        "dataset_version_id": version.json()["id"],
        "integration_id": integration.json()["id"],
    }


def dumps(value: object) -> str:
    return json.dumps(value)
