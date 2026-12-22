"""Evaluate an existing retriever in place: LangChain retrievers, LlamaIndex retrievers, or any function.

Nothing here imports those frameworks; objects are recognised by the methods they expose.
"""

import inspect
from collections.abc import Callable
from typing import Any

from evalops.domain.datasets import EvaluationCase
from evalops.domain.evaluation import ApplicationOutput
from evalops.domain.experiments import SideEffects
from evalops.domain.traces import RetrievedItem

_ID_KEYS = ("document_id", "doc_id", "id", "source")


def _from_langchain(document: Any) -> RetrievedItem:
    metadata = getattr(document, "metadata", {}) or {}
    identifier = next((metadata[key] for key in _ID_KEYS if key in metadata), getattr(document, "id", None))
    return RetrievedItem(
        document_id=str(identifier),
        chunk_id=_optional(metadata.get("chunk_id")),
        text=getattr(document, "page_content", None),
        score=metadata.get("score"),
    )


def _from_llamaindex(scored: Any) -> RetrievedItem:
    node = scored.node
    metadata = getattr(node, "metadata", {}) or {}
    identifier = next((metadata[key] for key in _ID_KEYS if key in metadata), node.node_id)
    return RetrievedItem(
        document_id=str(identifier), chunk_id=node.node_id, text=node.get_content(), score=scored.score
    )


def _optional(value: Any) -> str | None:
    return None if value is None else str(value)


def to_item(value: Any) -> RetrievedItem:
    if isinstance(value, RetrievedItem):
        return value
    if isinstance(value, dict):
        return RetrievedItem.model_validate(value)
    if hasattr(value, "node") and hasattr(value, "score"):
        return _from_llamaindex(value)
    if hasattr(value, "page_content"):
        return _from_langchain(value)
    raise TypeError(f"cannot read a retrieved item from {type(value).__name__}")


async def _call(retriever: Any, query: str) -> list[Any]:
    for method in ("ainvoke", "aretrieve", "invoke", "retrieve"):
        function = getattr(retriever, method, None)
        if callable(function):
            result = function(query)
            return list(await result if inspect.isawaitable(result) else result)
    if callable(retriever):
        result = retriever(query)
        return list(await result if inspect.isawaitable(result) else result)
    raise TypeError("retriever has no invoke, retrieve or call method")


class RetrieverApplication:
    """Runs the retriever on the case's query; ``generate`` (optional) turns query and items into an answer."""

    side_effects = SideEffects.NONE

    def __init__(
        self,
        retriever: Any,
        query_field: str = "question",
        generate: Callable[[str, list[RetrievedItem]], Any] | None = None,
    ) -> None:
        self._retriever = retriever
        self._query_field = query_field
        self._generate = generate

    async def invoke(self, case: EvaluationCase, correlation_id: str) -> ApplicationOutput:
        query = str(case.input.get(self._query_field, ""))
        items = [to_item(value) for value in await _call(self._retriever, query)]
        answer = None
        if self._generate is not None:
            generated = self._generate(query, items)
            answer = await generated if inspect.isawaitable(generated) else generated
        return ApplicationOutput(answer=answer, retrieved=items)
