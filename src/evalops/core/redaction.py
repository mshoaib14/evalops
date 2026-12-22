"""Removes secrets and, optionally, personal data from anything stored, logged or returned.

Redaction works on key names and on value shapes, because a token can arrive
under an innocent key (for example in an application's free-text answer).
"""

import re
from collections.abc import Mapping
from functools import cache
from typing import Any

from evalops.core.constants import REDACTION

REDACTED = "[REDACTED]"


@cache
def _sensitive_key() -> re.Pattern[str]:
    return re.compile(REDACTION.sensitive_key_pattern, re.IGNORECASE)


@cache
def _patterns(include_personal_data: bool) -> tuple[re.Pattern[str], ...]:
    sources = REDACTION.secret_value_patterns
    if include_personal_data:
        sources = sources + REDACTION.personal_data_patterns
    return tuple(re.compile(pattern, re.IGNORECASE) for pattern in sources)


def is_sensitive_key(key: str) -> bool:
    return bool(_sensitive_key().search(key))


def find_secrets(text: str) -> list[str]:
    """Secret-shaped substrings in ``text``. Used by the security evaluators."""
    return [match.group(0) for pattern in _patterns(False) for match in pattern.finditer(text)]


def redact_text(text: str, *, personal_data: bool = False) -> str:
    for pattern in _patterns(personal_data):
        text = pattern.sub(REDACTED, text)
    return text


def redact(value: Any, *, personal_data: bool = False, depth: int = 0) -> Any:
    """A copy of ``value`` with sensitive keys and secret-shaped strings replaced."""
    if depth > REDACTION.max_depth:
        return REDACTED
    if isinstance(value, Mapping):
        return {
            str(key): REDACTED
            if is_sensitive_key(str(key))
            else redact(item, personal_data=personal_data, depth=depth + 1)
            for key, item in value.items()
        }
    if isinstance(value, list | tuple):
        return [redact(item, personal_data=personal_data, depth=depth + 1) for item in value]
    if isinstance(value, str):
        return redact_text(value, personal_data=personal_data)
    return value
