"""Small path language for templates and response extraction: ``a.b[0].c``."""

import re
from typing import Any

_TOKEN = re.compile(r"([^.\[\]]+)|\[(\d+)\]")
_PLACEHOLDER = re.compile(r"\{\{\s*([A-Za-z0-9_.\[\]]+)\s*\}\}")


class PathError(KeyError):
    pass


def extract(data: Any, path: str) -> Any:
    current = data
    for name, index in _TOKEN.findall(path):
        try:
            current = current[int(index)] if index else current[name]
        except (KeyError, IndexError, TypeError) as exc:
            raise PathError(path) from exc
    return current


def extract_optional(data: Any, path: str | None) -> Any:
    if path is None:
        return None
    try:
        return extract(data, path)
    except PathError:
        return None


def render_template(template: Any, values: dict[str, Any]) -> Any:
    """A string that is one placeholder keeps the value's type; placeholders inside text become text."""
    if isinstance(template, dict):
        return {key: render_template(item, values) for key, item in template.items()}
    if isinstance(template, list):
        return [render_template(item, values) for item in template]
    if not isinstance(template, str):
        return template
    whole = _PLACEHOLDER.fullmatch(template.strip())
    if whole:
        return extract(values, whole.group(1))
    return _PLACEHOLDER.sub(lambda match: str(extract(values, match.group(1))), template)
