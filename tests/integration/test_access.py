"""Who can reach what: other organizations, read-only keys, revoked keys. Routes are enumerated from the app."""

import uuid

import httpx

from evalops.api.app import create_app
from tests.integration.conftest import Tenant, cases_jsonl, ready_experiment_inputs

MUTATING = {"post", "put", "patch", "delete"}
ANY = str(uuid.uuid4())
CASE = {"case_key": "a", "input": {"question": "q"}}
GATE = {"name": "g", "conditions": [{"id": "r", "metric": "rag.recall_at_k", "operator": "gte", "threshold": 0.5}]}
TRACE = {"trace_id": "t1", "spans": [{"span_id": "s1"}]}
JUDGE = {
    "name": "grader",
    "version": "1.0.0",
    "provider": "anthropic",
    "model": "claude-opus-5-5",
    "credential": "JUDGE_KEY",
}
# A valid body for every mutating route, so a refusal is the access check and not input validation.
BODIES: dict[tuple[str, str], object] = {
    ("post", "/projects"): {"slug": "another", "name": "Another"},
    ("put", "/projects/{project_id}/members"): {"subject": "someone", "role": "engineer"},
    ("delete", "/projects/{project_id}/members/{subject}"): None,
    ("post", "/projects/{project_id}/api-keys"): {"name": "k", "scopes": ["projects:read"]},
    ("delete", "/projects/{project_id}/api-keys/{key_id}"): None,
    ("put", "/prices"): {"model": "m", "input_per_million": 1, "output_per_million": 2},
    ("post", "/projects/{project_id}/datasets"): {"name": "d"},
    ("post", "/projects/{project_id}/datasets/{dataset_id}/versions"): {"cases": [CASE]},
    ("post", "/projects/{project_id}/datasets/{dataset_id}/versions/import"): "jsonl",
    ("post", "/projects/{project_id}/datasets/versions/{version_id}/purge"): None,
    ("post", "/projects/{project_id}/integrations"): {
        "name": "i",
        "kind": "python",
        "config": {"target": "examples.rag_regression.app:answer_v1"},
    },
    ("post", "/projects/{project_id}/judges"): JUDGE,
    ("post", "/projects/{project_id}/judges/{judge_id}/calibrations"): {
        "label_type": "categorical",
        "pairs": [{"case_key": "a", "human": "PASS", "judge": "PASS"}],
    },
    ("post", "/projects/{project_id}/suites"): {"name": "s", "evaluators": [{"name": "rag.retrieval"}]},
    ("post", "/projects/{project_id}/experiments"): {
        "name": "e",
        "suite_id": ANY,
        "dataset_version_id": ANY,
        "integration_id": ANY,
    },
    ("post", "/projects/{project_id}/experiments/{experiment_id}/cancel"): None,
    ("post", "/projects/{project_id}/baselines"): {"name": "b", "experiment_id": ANY},
    ("post", "/projects/{project_id}/quality-gates"): GATE,
    ("post", "/projects/{project_id}/quality-gates/{gate_id}/evaluate"): {"experiment_id": ANY},
    ("post", "/projects/{project_id}/results/{result_id}/reviews"): {"score": 1},
    ("post", "/projects/{project_id}/traces"): {"traces": [TRACE]},
    ("post", "/projects/{project_id}/otlp/v1/traces"): {"resourceSpans": []},
}


def mutating_routes() -> list[tuple[str, str]]:
    paths = create_app().openapi()["paths"]
    prefix = "/api/v1"
    return sorted(
        (method, path.removeprefix(prefix))
        for path, methods in paths.items()
        for method in methods
        if method in MUTATING
    )


def test_every_mutating_route_has_a_case_here() -> None:
    assert sorted(BODIES) == mutating_routes()


async def send(client: httpx.AsyncClient, method: str, path: str, project: str, key: str) -> httpx.Response:
    url = path.replace("{project_id}", project)
    for name in ("subject", "key_id", "dataset_id", "version_id", "judge_id", "experiment_id", "gate_id", "result_id"):
        url = url.replace(f"{{{name}}}", ANY)
    body = BODIES[(method, path)]
    headers = {"Authorization": f"Bearer {key}", "Idempotency-Key": "access-check-1"}
    if body == "jsonl":
        return await client.request(
            method, url, content=cases_jsonl(1), headers={**headers, "Content-Type": "application/x-ndjson"}
        )
    return await client.request(method, url, json=body, headers=headers)


async def test_a_read_only_key_is_refused_on_every_mutating_route(tenant: Tenant) -> None:
    viewer = await tenant.key_with("projects:read")
    allowed = {}
    for method, path in mutating_routes():
        response = await send(tenant.client, method, path, tenant.project_id, viewer)
        if response.status_code != 403:
            allowed[f"{method.upper()} {path}"] = response.status_code
    assert allowed == {}


async def test_another_organization_sees_nothing(tenant: Tenant, other_tenant: Tenant) -> None:
    inputs = await ready_experiment_inputs(tenant)
    stranger = {"Authorization": f"Bearer {other_tenant.key}"}
    assert (await tenant.client.get(tenant.path(), headers=stranger)).status_code == 404
    assert (await tenant.client.get(tenant.path("/datasets"), headers=stranger)).status_code == 404
    started = await other_tenant.post("/experiments", inputs, headers={"Idempotency-Key": "stranger-run-1"})
    assert started.status_code == 404
    assert (await other_tenant.get("/integrations")).json() == []


async def test_a_key_works_only_on_its_own_project(tenant: Tenant) -> None:
    other_project = str(uuid.uuid4())
    response = await tenant.client.get(f"/projects/{other_project}/datasets", headers=tenant.headers)
    assert response.status_code == 404


async def test_revoked_and_malformed_keys_are_refused(tenant: Tenant) -> None:
    created = await tenant.post("/api-keys", {"name": "temp", "scopes": ["projects:read"]})
    key, key_id = created.json()["key"], created.json()["id"]
    assert (await tenant.client.get("/me", headers={"Authorization": f"Bearer {key}"})).status_code == 200
    revoked = await tenant.client.delete(tenant.path(f"/api-keys/{key_id}"), headers=tenant.headers)
    assert revoked.status_code == 200
    assert (await tenant.client.get("/me", headers={"Authorization": f"Bearer {key}"})).status_code == 401
    assert (await tenant.client.get("/me", headers={"Authorization": f"Bearer {key}x"})).status_code == 401
    assert (await tenant.client.get("/me")).status_code == 401


async def test_errors_have_one_shape_and_a_correlation_id(tenant: Tenant) -> None:
    response = await tenant.client.get(
        "/me", headers={"Authorization": "Bearer nope", "X-Correlation-ID": "client-req-0001"}
    )
    body = response.json()
    assert set(body["error"]) >= {"category", "message"}
    assert response.headers["x-correlation-id"] == "client-req-0001"


async def test_oversized_and_chunked_bodies_are_refused(tenant: Tenant) -> None:
    url = tenant.path("/datasets")
    too_big = {**tenant.headers, "Content-Length": str(30 * 1024 * 1024)}
    assert (await tenant.client.post(url, content=b"{}", headers=too_big)).status_code == 413

    async def chunks():  # type: ignore[no-untyped-def]
        yield b'{"name": "streamed"}'

    assert (await tenant.client.post(url, content=chunks(), headers=tenant.headers)).status_code == 411
