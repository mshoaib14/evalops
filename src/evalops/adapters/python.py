"""Calls a Python function in the same process. Only targets on the operator's allowlist can be loaded."""

import importlib
import inspect
import time
from collections.abc import Callable, Iterable
from typing import Any

from evalops.adapters.application import coerce_output
from evalops.core.errors import ApplicationCallError, EvalOpsError, InvalidInputError
from evalops.domain.datasets import EvaluationCase
from evalops.domain.evaluation import ApplicationOutput
from evalops.domain.experiments import SideEffects


def is_allowed(target: str, allowed: Iterable[str]) -> bool:
    """``module:function``. A target is allowed when it, or its module followed by ``:*``, is listed."""
    module_name, _, attribute = target.partition(":")
    allowed_set = set(allowed)
    return bool(attribute) and (target in allowed_set or f"{module_name}:*" in allowed_set)


def load_target(target: str, allowed: Iterable[str]) -> Callable[..., Any]:
    if not is_allowed(target, allowed):
        raise InvalidInputError(f"python target '{target}' is not on this deployment's allowlist")
    module_name, _, attribute = target.partition(":")
    function: Any = getattr(importlib.import_module(module_name), attribute, None)
    if not callable(function):
        raise InvalidInputError(f"'{target}' is not a function")
    loaded: Callable[..., Any] = function
    return loaded


class PythonApplication:
    """The function receives the case input as a dict (and the case itself if it accepts a second argument)."""

    def __init__(self, function: Callable[..., Any], side_effects: SideEffects = SideEffects.NONE) -> None:
        self.side_effects = side_effects
        self._function = function
        self._wants_case = len(inspect.signature(function).parameters) > 1

    async def invoke(self, case: EvaluationCase, correlation_id: str) -> ApplicationOutput:
        arguments: tuple[Any, ...] = (case.input, case) if self._wants_case else (case.input,)
        started = time.perf_counter()
        try:
            result = self._function(*arguments)
            if inspect.isawaitable(result):
                result = await result
        except EvalOpsError:
            raise
        except Exception as exc:
            raise ApplicationCallError(f"application raised {type(exc).__name__}") from exc
        output = coerce_output(result)
        if output.latency_ms is None:
            output.latency_ms = (time.perf_counter() - started) * 1000
        return output
