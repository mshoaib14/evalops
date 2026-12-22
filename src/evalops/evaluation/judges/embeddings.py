"""Embeddings for semantic similarity, from any OpenAI-style ``/embeddings`` endpoint."""

import math
from typing import Protocol

import httpx

from evalops.core.constants import JUDGE_RETRY
from evalops.core.errors import JudgeError
from evalops.evaluation.judges.providers import post_json


class Embedder(Protocol):
    model: str

    async def embed(self, texts: list[str]) -> list[list[float]]: ...


class OpenAICompatibleEmbedder:
    def __init__(self, client: httpx.AsyncClient, base_url: str, model: str, api_key: str | None = None) -> None:
        self.model = model
        self._client = client
        self._url = f"{base_url.rstrip('/')}/embeddings"
        self._headers = {"authorization": f"Bearer {api_key}"} if api_key else {}

    async def embed(self, texts: list[str]) -> list[list[float]]:
        payload = await post_json(
            self._client, self._url, self._headers, {"model": self.model, "input": texts}, JUDGE_RETRY
        )
        rows = sorted(payload.get("data", []), key=lambda row: row.get("index", 0))
        if len(rows) != len(texts):
            raise JudgeError("embedding provider returned the wrong number of vectors")
        return [list(map(float, row["embedding"])) for row in rows]


def cosine(left: list[float], right: list[float]) -> float:
    norm = math.sqrt(sum(x * x for x in left)) * math.sqrt(sum(y * y for y in right))
    if norm == 0:
        return 0.0
    return sum(x * y for x, y in zip(left, right, strict=True)) / norm
