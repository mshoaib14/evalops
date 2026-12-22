"""A release check end to end through the SDK: versions, two experiments, a baseline, a gate, reviews, traces."""

import asyncio
import contextlib
import json
from collections.abc import AsyncIterator

import httpx
import pytest

from evalops.api.app import create_app
from evalops.api.dependencies import Services
from evalops.core.config import Settings
from evalops.infrastructure.database.session import Database
from evalops.sdk.client import AsyncEvalOps, EvalOpsAPIError
from evalops.worker.loop import Worker
from tests.integration.conftest import Tenant, cases_jsonl

APP = "examples.rag_regression.app"
RECALL_HOLDS = {
    "id": "no-drop",
    "metric": "rag.recall_at_k",
    "operator": "gte",
    "threshold": 0,
    "compare_to": "baseline_delta",
}


@pytest.fixture
async def sdk(app_db: Database, settings: Settings, tenant: Tenant) -> AsyncIterator[AsyncEvalOps]:
    app = create_app(Services(app_db, settings, None))
    client = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://evalops.test")
    async with AsyncEvalOps("http://evalops.test", tenant.key, client=client) as evalops:
        yield evalops


@contextlib.asynccontextmanager
async def running_worker(worker_db: Database, settings: Settings) -> AsyncIterator[None]:
    worker = Worker(worker_db, settings)
    task = asyncio.create_task(worker.run_forever())
    try:
        yield
    finally:
        worker.stop()
        await task


async def run_experiment(sdk: AsyncEvalOps, project: str, body: dict[str, str]) -> str:
    started = await sdk.start_experiment(project, body)
    finished = await sdk.wait(project, started["id"], poll_seconds=0.05, max_wait_seconds=60)
    assert finished["status"] == "COMPLETED"
    return str(started["id"])


async def test_release_check(sdk: AsyncEvalOps, tenant: Tenant, worker_db: Database, settings: Settings) -> None:
    project = tenant.project_id
    dataset = await sdk.create_dataset(project, "questions")
    first = await sdk.import_cases(project, dataset["id"], cases_jsonl(5))
    removed = json.loads(cases_jsonl(1))["case_key"]
    derived = await sdk._json(
        "POST",
        f"/projects/{project}/datasets/{dataset['id']}/versions",
        json={"parent_version_id": first["id"], "changes": {"remove": [removed]}},
    )
    assert (derived["number"], derived["case_count"]) == (2, 4)
    exported = await sdk.request("GET", f"/projects/{project}/datasets/versions/{derived['id']}/export")
    assert len(exported.text.strip().splitlines()) == 4

    suite = await sdk.create(
        project, "suites", {"name": "retrieval", "evaluators": [{"name": "rag.retrieval", "config": {"k": 3}}]}
    )
    bodies = {
        name: {
            "name": name,
            "suite_id": suite["id"],
            "dataset_version_id": first["id"],
            "integration_id": (
                await sdk.create(
                    project, "integrations", {"name": name, "kind": "python", "config": {"target": f"{APP}:{name}"}}
                )
            )["id"],
        }
        for name in ("answer_v1", "answer_v2")
    }
    async with running_worker(worker_db, settings):
        v1 = await run_experiment(sdk, project, bodies["answer_v1"])
        v2 = await run_experiment(sdk, project, bodies["answer_v2"])

    await sdk.create(project, "baselines", {"name": "release", "experiment_id": v1})
    comparison = await sdk._json("GET", f"/projects/{project}/experiments/{v2}/compare", params={"baseline": "release"})
    assert {item["metric"] for item in comparison["metrics"]} >= {"rag.recall_at_k"}
    gate = await sdk.create(project, "quality-gates", {"name": "release", "conditions": [RECALL_HOLDS]})
    evaluation = await sdk.evaluate_gate(project, gate["id"], v2, baseline="release")
    assert evaluation["report"]["outcome"] == "PASSED"
    for output in ("json", "markdown", "html", "csv"):
        assert await sdk.report(project, v2, output)

    [run, *_] = await sdk._json("GET", f"/projects/{project}/experiments/{v2}/runs")
    [stored, *_] = await sdk._json("GET", f"/projects/{project}/experiments/{v2}/runs/{run['id']}/results")
    review = await sdk._json(
        "POST",
        f"/projects/{project}/results/{stored['id']}/reviews",
        json={"score": 0, "disagrees_with_evaluator": True},
    )
    assert review["disagrees_with_evaluator"] is True

    await sdk.request("POST", f"/projects/{project}/datasets/versions/{first['id']}/purge")
    with pytest.raises(EvalOpsAPIError) as purged:
        await sdk.start_experiment(project, bodies["answer_v2"])
    assert purged.value.status == 409


async def test_traces_from_the_sdk_and_from_otlp(sdk: AsyncEvalOps, tenant: Tenant) -> None:
    project = tenant.project_id
    stored = await sdk.ingest_traces(
        project, [{"trace_id": "t-1", "correlation_id": "eo-abc12345", "spans": [{"span_id": "s1"}]}]
    )
    assert stored["stored"] == 1
    span = {
        "traceId": "0af7651916cd43dd8448eb211c80319c",
        "spanId": "b7ad6b7169203331",
        "name": "agent",
        "attributes": [],
    }
    otlp = await sdk.request(
        "POST", f"/projects/{project}/otlp/v1/traces", json={"resourceSpans": [{"scopeSpans": [{"spans": [span]}]}]}
    )
    assert otlp.status_code == 200
    listed = await sdk._json("GET", f"/projects/{project}/traces")
    assert {row["source"] for row in listed} >= {"direct"}
    assert len(listed) == 2
    found = await sdk._json("GET", f"/projects/{project}/traces", params={"correlation_id": "eo-abc12345"})
    assert [row["trace_id"] for row in found] == ["t-1"]
    events = await sdk._json("GET", f"/projects/{project}/audit-events")
    assert "api_key.created" in {event["action"] for event in events}
