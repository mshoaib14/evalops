"""Calls an application over HTTP, through the egress guard. Credentials are secret references."""

import time
from typing import Any, Literal

import httpx
from pydantic import BaseModel, ConfigDict, Field

from evalops.adapters.application import coerce_output
from evalops.adapters.paths import PathError, extract, extract_optional, render_template
from evalops.core.errors import ApplicationCallError, CallTimeoutError, InvalidInputError
from evalops.core.redaction import is_sensitive_key
from evalops.core.secrets import SecretResolver
from evalops.domain.datasets import EvaluationCase
from evalops.domain.evaluation import ApplicationOutput
from evalops.domain.experiments import SideEffects
from evalops.domain.traces import RetrievedItem, Trace


class HttpAuth(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: Literal["bearer", "header"] = "bearer"
    secret: str = Field(description="Name of the secret holding the credential.")
    header: str = "Authorization"


class ResponseMapping(BaseModel):
    model_config = ConfigDict(extra="forbid")

    answer: str | None = "answer"
    structured: str | None = None
    retrieved: str | None = None
    retrieved_id: str = "id"
    retrieved_chunk_id: str | None = None
    retrieved_text: str | None = "text"
    retrieved_score: str | None = "score"
    citations: str | None = None
    trace: str | None = None
    input_tokens: str | None = None
    output_tokens: str | None = None
    model: str | None = None


class HttpApplicationConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    url: str
    method: Literal["POST", "PUT", "GET"] = "POST"
    headers: dict[str, str] = Field(default_factory=dict)
    auth: HttpAuth | None = None
    body: dict[str, Any] | list[Any] | None = Field(
        default_factory=lambda: {"input": "{{input}}"},
        description="JSON template; placeholders such as {{input.question}} read the case.",
    )
    response: ResponseMapping = Field(default_factory=ResponseMapping)
    timeout_seconds: float = Field(default=30.0, gt=0, le=600)
    side_effects: SideEffects = SideEffects.NONE

    def model_post_init(self, _: Any) -> None:
        secret_headers = [name for name in self.headers if is_sensitive_key(name)]
        if secret_headers:
            raise ValueError(f"put credentials in 'auth', not in headers: {secret_headers}")


def _retrieved(payload: Any, mapping: ResponseMapping) -> list[RetrievedItem]:
    items = extract_optional(payload, mapping.retrieved) or []
    if not isinstance(items, list):
        raise ApplicationCallError("retrieved items are not a list")
    return [
        RetrievedItem(
            document_id=str(extract(item, mapping.retrieved_id)),
            chunk_id=_optional_str(extract_optional(item, mapping.retrieved_chunk_id)),
            text=_optional_str(extract_optional(item, mapping.retrieved_text)),
            score=extract_optional(item, mapping.retrieved_score),
        )
        for item in items
    ]


def _optional_str(value: Any) -> str | None:
    return None if value is None else str(value)


def map_response(payload: Any, mapping: ResponseMapping, latency_ms: float) -> ApplicationOutput:
    try:
        trace = extract_optional(payload, mapping.trace)
        raw = {
            "answer": _optional_str(extract_optional(payload, mapping.answer)),
            "structured": extract_optional(payload, mapping.structured),
            "retrieved": _retrieved(payload, mapping),
            "citations": [str(item) for item in extract_optional(payload, mapping.citations) or []],
            "trace": Trace.model_validate(trace) if trace is not None else None,
            "latency_ms": latency_ms,
            "input_tokens": extract_optional(payload, mapping.input_tokens),
            "output_tokens": extract_optional(payload, mapping.output_tokens),
            "model": _optional_str(extract_optional(payload, mapping.model)),
        }
    except (PathError, ValueError) as exc:
        raise ApplicationCallError(f"response did not match the mapping ({exc})") from exc
    return coerce_output(raw)


class HttpApplication:
    def __init__(self, config: HttpApplicationConfig, client: httpx.AsyncClient, secrets: SecretResolver) -> None:
        self.config = config
        self.side_effects = config.side_effects
        self._client = client
        self._secrets = secrets

    def _headers(self, correlation_id: str) -> dict[str, str]:
        headers = {**self.config.headers, "X-Correlation-ID": correlation_id}
        auth = self.config.auth
        if auth is not None:
            value = self._secrets.resolve(auth.secret)
            headers[auth.header] = f"Bearer {value}" if auth.kind == "bearer" else value
        return headers

    def _body(self, case: EvaluationCase) -> Any:
        values = {"input": case.input, "case_key": case.case_key, "metadata": case.metadata}
        try:
            return render_template(self.config.body, values)
        except PathError as exc:
            raise InvalidInputError(f"request template refers to a missing case field: {exc}") from exc

    async def invoke(self, case: EvaluationCase, correlation_id: str) -> ApplicationOutput:
        body = self._body(case) if self.config.method != "GET" else None
        started = time.perf_counter()
        try:
            response = await self._client.request(
                self.config.method,
                self.config.url,
                json=body,
                headers=self._headers(correlation_id),
                timeout=self.config.timeout_seconds,
            )
        except httpx.TimeoutException as exc:
            raise CallTimeoutError("application call timed out") from exc
        except httpx.TransportError as exc:
            raise ApplicationCallError(f"application unreachable ({type(exc).__name__})") from exc
        latency_ms = (time.perf_counter() - started) * 1000
        if response.status_code >= 400:
            raise ApplicationCallError(f"application returned HTTP {response.status_code}")
        try:
            payload = response.json()
        except ValueError as exc:
            raise ApplicationCallError("application response is not JSON") from exc
        return map_response(payload, self.config.response, latency_ms)
