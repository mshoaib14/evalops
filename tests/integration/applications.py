"""Applications the worker tests call. Loaded through the Python allowlist like any user target."""

from collections import Counter
from typing import Any

from evalops.core.errors import ApplicationCallError, CallTimeoutError

_calls: Counter[str] = Counter()


def answer(case_input: dict[str, Any]) -> dict[str, Any]:
    return {"answer": "ok", "retrieved": [{"document_id": "retention"}]}


def flaky_once(case_input: dict[str, Any], case: Any) -> dict[str, Any]:
    _calls[case.case_key] += 1
    if _calls[case.case_key] == 1:
        raise ApplicationCallError("first call fails")
    return answer(case_input)


def times_out(case_input: dict[str, Any]) -> dict[str, Any]:
    raise CallTimeoutError("no reply in time")
