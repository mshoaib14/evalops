"""Async client, and a blocking wrapper for scripts and notebooks.

Authenticate with a project API key (``eo_...``) or an access token from your identity provider.
"""

import asyncio
import uuid
from collections.abc import Coroutine, Sequence
from typing import Any

import httpx

from evalops.domain.datasets import EvaluationCase
from evalops.evaluation.results import ResultSet

FINISHED = frozenset({"COMPLETED", "FAILED", "CANCELLED"})
_ApiPath = str


class EvalOpsAPIError(Exception):
    def __init__(self, status: int, category: str, message: str, details: dict[str, Any]) -> None:
        super().__init__(f"{status} {category}: {message}")
        self.status, self.category, self.message, self.details = status, category, message, details


class AsyncEvalOps:
    def __init__(self, base_url: str, token: str, *, timeout: float = 60.0, client: httpx.AsyncClient | None = None):
        self._client = client or httpx.AsyncClient(base_url=base_url.rstrip("/"), timeout=timeout)
        self._headers = {"Authorization": f"Bearer {token}"}

    async def aclose(self) -> None:
        await self._client.aclose()

    async def __aenter__(self) -> "AsyncEvalOps":
        return self

    async def __aexit__(self, *_: object) -> None:
        await self.aclose()

    async def request(self, method: str, path: _ApiPath, **kwargs: Any) -> httpx.Response:
        headers = {**self._headers, **kwargs.pop("headers", {})}
        response = await self._client.request(method, f"/api/v1{path}", headers=headers, **kwargs)
        if response.status_code >= 400:
            try:
                error = response.json()["error"]
            except (ValueError, KeyError):
                error = {"category": "unknown", "message": response.text[:200], "details": {}}
            raise EvalOpsAPIError(response.status_code, error["category"], error["message"], error.get("details", {}))
        return response

    async def _json(self, method: str, path: _ApiPath, **kwargs: Any) -> Any:
        response = await self.request(method, path, **kwargs)
        return response.json() if response.content else None

    async def me(self) -> dict[str, Any]:
        result: dict[str, Any] = await self._json("GET", "/me")
        return result

    async def create_project(self, slug: str, name: str, description: str | None = None) -> dict[str, Any]:
        body = {"slug": slug, "name": name, "description": description}
        result: dict[str, Any] = await self._json("POST", "/projects", json=body)
        return result

    async def create_dataset(self, project: str, name: str, description: str | None = None) -> dict[str, Any]:
        body = {"name": name, "description": description}
        result: dict[str, Any] = await self._json("POST", f"/projects/{project}/datasets", json=body)
        return result

    async def import_cases(self, project: str, dataset: str, cases: Sequence[EvaluationCase] | str) -> dict[str, Any]:
        """Creates a new version from cases, or from a JSON Lines string."""
        body = cases if isinstance(cases, str) else "".join(case.model_dump_json() + "\n" for case in cases)
        result: dict[str, Any] = await self._json(
            "POST",
            f"/projects/{project}/datasets/{dataset}/versions/import",
            content=body.encode(),
            headers={"Content-Type": "application/x-ndjson"},
        )
        return result

    async def create(self, project: str, collection: str, body: dict[str, Any]) -> dict[str, Any]:
        """Creates an integration, judge, suite, quality gate or baseline: ``collection`` is its path segment."""
        result: dict[str, Any] = await self._json("POST", f"/projects/{project}/{collection}", json=body)
        return result

    async def start_experiment(self, project: str, body: dict[str, Any], idempotency_key: str | None = None) -> Any:
        key = idempotency_key or uuid.uuid4().hex
        return await self._json("POST", f"/projects/{project}/experiments", json=body, headers={"Idempotency-Key": key})

    async def experiment(self, project: str, experiment: str) -> dict[str, Any]:
        result: dict[str, Any] = await self._json("GET", f"/projects/{project}/experiments/{experiment}")
        return result

    async def wait(
        self, project: str, experiment: str, *, poll_seconds: float = 2.0, max_wait_seconds: float = 3600
    ) -> Any:
        loop = asyncio.get_running_loop()
        deadline = loop.time() + max_wait_seconds
        while True:
            current = await self.experiment(project, experiment)
            if current["status"] in FINISHED:
                return current
            if loop.time() > deadline:
                raise TimeoutError(f"experiment {experiment} still {current['status']} after {max_wait_seconds:.0f}s")
            await asyncio.sleep(poll_seconds)

    async def results(self, project: str, experiment: str) -> ResultSet:
        return ResultSet.model_validate(
            await self._json("GET", f"/projects/{project}/experiments/{experiment}/results")
        )

    async def report(self, project: str, experiment: str, output: str = "markdown", **params: str) -> str:
        path = f"/projects/{project}/experiments/{experiment}/report"
        response = await self.request("GET", path, params={"format": output, **params})
        return response.text

    async def evaluate_gate(self, project: str, gate: str, experiment: str, baseline: str | None = None) -> Any:
        body = {"experiment_id": experiment, "baseline": baseline}
        return await self._json("POST", f"/projects/{project}/quality-gates/{gate}/evaluate", json=body)

    async def ingest_traces(self, project: str, traces: list[dict[str, Any]]) -> Any:
        return await self._json("POST", f"/projects/{project}/traces", json={"traces": traces})


class EvalOps:
    """Blocking client. Each call runs the async client on a private event loop."""

    def __init__(self, base_url: str, token: str, *, timeout: float = 60.0) -> None:
        self._runner = asyncio.Runner()
        self._async = self._runner.run(_build(base_url, token, timeout))

    def _run[T](self, coroutine: Coroutine[Any, Any, T]) -> T:
        return self._runner.run(coroutine)

    def close(self) -> None:
        self._run(self._async.aclose())
        self._runner.close()

    def __enter__(self) -> "EvalOps":
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

    def __getattr__(self, name: str) -> Any:
        method = getattr(self._async, name)
        if not callable(method):
            return method
        return lambda *args, **kwargs: self._run(method(*args, **kwargs))


async def _build(base_url: str, token: str, timeout_seconds: float) -> AsyncEvalOps:
    return AsyncEvalOps(base_url, token, timeout=timeout_seconds)
