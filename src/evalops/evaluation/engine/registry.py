"""Built-in evaluators, by name and version. Suites pin exact versions."""

import importlib
from typing import Any

from evalops.core.errors import InvalidInputError, NotFoundError
from evalops.evaluation.engine.base import Evaluator

_REGISTRY: dict[str, dict[str, type[Evaluator[Any]]]] = {}


def register[E: type[Evaluator[Any]]](evaluator: E) -> E:
    versions = _REGISTRY.setdefault(evaluator.name, {})
    if evaluator.version in versions:
        raise ValueError(f"{evaluator.name}@{evaluator.version} is registered twice")
    versions[evaluator.version] = evaluator
    return evaluator


def _version_key(version: str) -> tuple[int, ...]:
    return tuple(int(part) for part in version.split("."))


def resolve(name: str, version: str | None = None) -> type[Evaluator[Any]]:
    _load_builtins()
    versions = _REGISTRY.get(name)
    if not versions:
        raise NotFoundError(f"unknown evaluator '{name}'")
    if version is None:
        return versions[max(versions, key=_version_key)]
    if version not in versions:
        raise NotFoundError(f"evaluator '{name}' has no version {version}")
    return versions[version]


def build(name: str, version: str | None, config: dict[str, Any] | None) -> Evaluator[Any]:
    evaluator = resolve(name, version)
    try:
        return evaluator.from_config(config)
    except ValueError as exc:
        raise InvalidInputError(f"invalid configuration for {name}", details={"error": str(exc)}) from exc


def catalog() -> list[type[Evaluator[Any]]]:
    _load_builtins()
    return [evaluator for versions in _REGISTRY.values() for evaluator in versions.values()]


_BUILTIN_MODULES = ("agent", "general", "model", "performance", "rag", "security")


def _load_builtins() -> None:
    # Importing the metric modules registers them; repeated imports are no-ops.
    for module in _BUILTIN_MODULES:
        importlib.import_module(f"evalops.evaluation.metrics.{module}")
