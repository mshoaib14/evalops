"""Model providers for judges, over plain HTTP so every call goes through the egress guard."""

import asyncio
import hashlib
import json
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

import httpx

from evalops.core.constants import ANTHROPIC_API, JUDGE_RETRY, RetryRules
from evalops.core.errors import CallTimeoutError, JudgeError


@dataclass(frozen=True)
class CompletionRequest:
    system: str
    messages: tuple[Mapping[str, str], ...]
    model: str
    max_tokens: int
    effort: str | None = None
    temperature: float | None = None


@dataclass(frozen=True)
class Completion:
    text: str
    input_tokens: int
    output_tokens: int
    model: str


class CompletionProvider(Protocol):
    async def complete(self, request: CompletionRequest) -> Completion: ...


def _retry_delay(response: httpx.Response | None, attempt: int, rules: RetryRules) -> float:
    header = response.headers.get("retry-after") if response is not None else None
    if header and header.replace(".", "", 1).isdigit():
        return min(float(header), rules.max_delay_seconds)
    return min(rules.base_delay_seconds * 2**attempt, rules.max_delay_seconds)


class _RetryableError(Exception):
    def __init__(self, final: Exception, response: httpx.Response | None = None) -> None:
        self.final = final
        self.response = response


async def _attempt(
    client: httpx.AsyncClient, url: str, headers: Mapping[str, str], body: Mapping[str, Any], rules: RetryRules
) -> dict[str, Any]:
    try:
        response = await client.post(url, headers=dict(headers), json=body)
    except httpx.TimeoutException as exc:
        raise _RetryableError(CallTimeoutError("judge call timed out")) from exc
    except httpx.TransportError as exc:
        raise _RetryableError(JudgeError(f"judge provider unreachable ({type(exc).__name__})")) from exc
    if response.status_code >= 400:
        error = JudgeError(f"judge provider returned HTTP {response.status_code}")
        if response.status_code in rules.retry_statuses:
            raise _RetryableError(error, response)
        raise error
    payload: dict[str, Any] = response.json()
    return payload


async def post_json(
    client: httpx.AsyncClient, url: str, headers: Mapping[str, str], body: Mapping[str, Any], rules: RetryRules
) -> dict[str, Any]:
    """POST with capped retries on transient failures. Errors never carry the request body or headers."""
    for attempt in range(rules.max_attempts):
        try:
            return await _attempt(client, url, headers, body, rules)
        except _RetryableError as retryable:
            if attempt + 1 == rules.max_attempts:
                raise retryable.final from retryable
            await asyncio.sleep(_retry_delay(retryable.response, attempt, rules))
    raise JudgeError("judge provider did not answer")


class AnthropicProvider:
    def __init__(self, client: httpx.AsyncClient, api_key: str, base_url: str | None = None) -> None:
        self._client = client
        self._api_key = api_key
        self._url = f"{(base_url or ANTHROPIC_API['base_url']).rstrip('/')}/v1/messages"

    async def complete(self, request: CompletionRequest) -> Completion:
        body: dict[str, Any] = {
            "model": request.model,
            "max_tokens": request.max_tokens,
            "system": request.system,
            "messages": list(request.messages),
        }
        if request.effort:
            body["output_config"] = {"effort": request.effort}
        headers = {"x-api-key": self._api_key, "anthropic-version": ANTHROPIC_API["version"]}
        payload = await post_json(self._client, self._url, headers, body, JUDGE_RETRY)
        if payload.get("stop_reason") == "refusal":
            raise JudgeError("judge model declined the request")
        # Thinking blocks come back too; only text blocks are the reply.
        text = "".join(block.get("text", "") for block in payload.get("content", []) if block.get("type") == "text")
        usage = payload.get("usage", {})
        return Completion(text, usage.get("input_tokens", 0), usage.get("output_tokens", 0), payload.get("model", ""))


class OpenAICompatibleProvider:
    """Any server with an OpenAI-style ``/chat/completions`` endpoint (hosted or self-hosted)."""

    def __init__(self, client: httpx.AsyncClient, api_key: str | None, base_url: str) -> None:
        self._client = client
        self._api_key = api_key
        self._url = f"{base_url.rstrip('/')}/chat/completions"

    async def complete(self, request: CompletionRequest) -> Completion:
        body: dict[str, Any] = {
            "model": request.model,
            "max_tokens": request.max_tokens,
            "messages": [{"role": "system", "content": request.system}, *request.messages],
            "response_format": {"type": "json_object"},
        }
        if request.temperature is not None:
            body["temperature"] = request.temperature
        headers = {"authorization": f"Bearer {self._api_key}"} if self._api_key else {}
        payload = await post_json(self._client, self._url, headers, body, JUDGE_RETRY)
        choices = payload.get("choices") or [{}]
        text = (choices[0].get("message") or {}).get("content") or ""
        usage = payload.get("usage", {})
        return Completion(
            text, usage.get("prompt_tokens", 0), usage.get("completion_tokens", 0), payload.get("model", "")
        )


def request_key(request: CompletionRequest) -> str:
    # Settings that change the reply are part of the key, so a changed judge never replays an old answer.
    material = json.dumps(
        {
            "model": request.model,
            "system": request.system,
            "messages": list(request.messages),
            "effort": request.effort,
            "temperature": request.temperature,
        },
        sort_keys=True,
    )
    return hashlib.sha256(material.encode()).hexdigest()


class RecordedProvider:
    """Replays judge replies recorded earlier, keyed by the exact request. A request never recorded fails."""

    def __init__(self, recordings: Mapping[str, Completion]) -> None:
        self._recordings = dict(recordings)

    @classmethod
    def from_file(cls, path: Path) -> "RecordedProvider":
        recordings: dict[str, Completion] = {}
        for line in path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                row = json.loads(line)
                recordings[row["key"]] = Completion(**row["completion"])
        return cls(recordings)

    async def complete(self, request: CompletionRequest) -> Completion:
        recorded = self._recordings.get(request_key(request))
        if recorded is None:
            raise JudgeError("no recorded judge reply for this request")
        return recorded


class RecordingProvider:
    """Wraps a live provider and appends every reply to a file that ``RecordedProvider`` can replay."""

    def __init__(self, inner: CompletionProvider, path: Path) -> None:
        self._inner = inner
        self._path = path

    async def complete(self, request: CompletionRequest) -> Completion:
        completion = await self._inner.complete(request)
        row = {"key": request_key(request), "completion": completion.__dict__}
        with self._path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(row) + "\n")
        return completion
