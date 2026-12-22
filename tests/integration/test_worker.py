"""The run lifecycle with real workers: claims, retries, lost workers, cancellation, idempotent starts."""

import asyncio
import uuid
from typing import Any

import pytest
from sqlalchemy import select

from evalops.core.config import Settings
from evalops.infrastructure.database.models import ExperimentRun
from evalops.infrastructure.database.session import Database
from evalops.worker import processor
from evalops.worker.loop import Worker
from tests.integration.conftest import Tenant, ready_experiment_inputs

APPS = "tests.integration.applications"


async def start(tenant: Tenant, inputs: dict[str, str], key: str | None = None, **extra: Any) -> dict[str, Any]:
    response = await tenant.post(
        "/experiments", {**inputs, **extra}, headers={"Idempotency-Key": key or uuid.uuid4().hex}
    )
    assert response.status_code in (200, 201), response.text
    return dict(response.json())


async def drain(worker: Worker, tenant: Tenant, experiment: str, rounds: int = 30) -> dict[str, Any]:
    for _ in range(rounds):
        await worker.run_once()
        current = (await tenant.get(f"/experiments/{experiment}")).json()
        if current["status"] in ("COMPLETED", "CANCELLED", "FAILED"):
            return dict(current)
        await asyncio.sleep(0.05)
    raise AssertionError(f"experiment {experiment} did not finish: {current}")


async def runs(database: Database, tenant: Tenant, experiment: str) -> list[ExperimentRun]:
    async with database.tenant_session(uuid.UUID(tenant.organization_id)) as session:
        return list(
            await session.scalars(select(ExperimentRun).where(ExperimentRun.experiment_id == uuid.UUID(experiment)))
        )


async def integration(tenant: Tenant, target: str, side_effects: str = "none") -> str:
    response = await tenant.post(
        "/integrations",
        {
            "name": f"{target}-{side_effects}",
            "kind": "python",
            "config": {"target": target},
            "side_effects": side_effects,
        },
    )
    assert response.status_code == 201, response.text
    return str(response.json()["id"])


@pytest.fixture
def worker(worker_db: Database, settings: Settings) -> Worker:
    return Worker(worker_db, settings)


async def test_an_experiment_runs_to_a_gate_and_a_report(tenant: Tenant, worker: Worker) -> None:
    inputs = await ready_experiment_inputs(tenant, count=5)
    experiment = await start(tenant, inputs)
    finished = await drain(worker, tenant, experiment["id"])
    assert finished["runs"] == {"SUCCEEDED": 5}
    results = (await tenant.get(f"/experiments/{experiment['id']}/results")).json()
    assert len(results["cases"]) == 5
    gate = await tenant.post(
        "/quality-gates",
        {"name": "g", "conditions": [{"id": "r", "metric": "rag.recall_at_k", "operator": "gte", "threshold": 0.5}]},
    )
    evaluation = await tenant.post(f"/quality-gates/{gate.json()['id']}/evaluate", {"experiment_id": experiment["id"]})
    assert evaluation.json()["report"]["outcome"] == "PASSED"
    report = await tenant.get(f"/experiments/{experiment['id']}/report", params={"format": "markdown"})
    assert report.status_code == 200
    assert "rag.recall_at_k" in report.text


async def test_the_same_idempotency_key_starts_one_experiment(tenant: Tenant) -> None:
    inputs = await ready_experiment_inputs(tenant)
    first = await start(tenant, inputs, key="commit-abc123")
    again = await start(tenant, inputs, key="commit-abc123")
    assert again["id"] == first["id"]
    conflict = await tenant.post(
        "/experiments",
        {**inputs, "name": "other", "integration_id": await integration(tenant, f"{APPS}:answer")},
        headers={"Idempotency-Key": "commit-abc123"},
    )
    assert conflict.status_code == 409


async def test_two_workers_never_claim_the_same_run(tenant: Tenant, worker_db: Database, settings: Settings) -> None:
    inputs = await ready_experiment_inputs(tenant, count=12)
    experiment = await start(tenant, inputs, max_concurrency=64)
    first, second = Worker(worker_db, settings), Worker(worker_db, settings)
    claimed_a, claimed_b = await asyncio.gather(first.claim(), second.claim())
    ids_a, ids_b = {run for run, _ in claimed_a}, {run for run, _ in claimed_b}
    # A worker that finds every candidate row locked by the other one claims nothing this round; that is fine.
    assert ids_a | ids_b
    assert not ids_a & ids_b
    for run in await runs(worker_db, tenant, experiment["id"]):
        expected = first.id if run.id in ids_a else second.id if run.id in ids_b else None
        assert run.lease_owner == expected


async def test_a_safe_transient_failure_is_retried(
    tenant: Tenant, worker: Worker, worker_db: Database, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(processor, "RETRY_BACKOFF_SECONDS", (0,))
    inputs = await ready_experiment_inputs(tenant)
    inputs["integration_id"] = await integration(tenant, f"{APPS}:flaky_once")
    experiment = await start(tenant, inputs)
    finished = await drain(worker, tenant, experiment["id"])
    assert finished["runs"] == {"SUCCEEDED": 3}
    assert {run.attempts for run in await runs(worker_db, tenant, experiment["id"])} == {2}


async def test_a_timeout_on_an_unsafe_app_is_unknown_and_never_retried(
    tenant: Tenant, worker: Worker, worker_db: Database
) -> None:
    inputs = await ready_experiment_inputs(tenant)
    inputs["integration_id"] = await integration(tenant, f"{APPS}:times_out", "unsafe")
    experiment = await start(tenant, inputs, max_attempts=3)
    finished = await drain(worker, tenant, experiment["id"])
    assert finished["runs"] == {"UNKNOWN_OUTCOME": 3}
    assert {run.attempts for run in await runs(worker_db, tenant, experiment["id"])} == {1}


async def lose_a_worker(worker_db: Database, settings: Settings) -> None:
    """A worker claims runs, starts calling the application, and dies with its lease running out."""
    short = settings.model_copy(update={"worker_lease_seconds": 1})
    dead = Worker(worker_db, short)
    for run_id, organization_id in await dead.claim():
        await dead._processor._start(run_id, organization_id)
    await asyncio.sleep(1.2)


@pytest.mark.parametrize(("side_effects", "outcome"), [("none", "SUCCEEDED"), ("unsafe", "UNKNOWN_OUTCOME")])
async def test_runs_of_a_lost_worker_are_swept(
    tenant: Tenant, worker: Worker, worker_db: Database, settings: Settings, side_effects: str, outcome: str
) -> None:
    inputs = await ready_experiment_inputs(tenant)
    inputs["integration_id"] = await integration(tenant, f"{APPS}:answer", side_effects)
    experiment = await start(tenant, inputs)
    await lose_a_worker(worker_db, settings)
    finished = await drain(worker, tenant, experiment["id"])
    assert finished["runs"] == {outcome: 3}


async def test_cancelling_before_any_run_cancels_every_run(tenant: Tenant, worker: Worker) -> None:
    inputs = await ready_experiment_inputs(tenant)
    experiment = await start(tenant, inputs)
    cancelled = await tenant.post(f"/experiments/{experiment['id']}/cancel", None)
    assert cancelled.json()["status"] == "CANCELLED"
    assert (await tenant.get(f"/experiments/{experiment['id']}")).json()["runs"] == {"CANCELLED": 3}
