"""The application contract: one case in, one output out. Adapters never touch the database."""

import json
from typing import Any, Protocol

from evalops.core.constants import LIMITS
from evalops.core.errors import ApplicationCallError
from evalops.domain.datasets import EvaluationCase
from evalops.domain.evaluation import ApplicationOutput
from evalops.domain.experiments import SideEffects


class Application(Protocol):
    side_effects: SideEffects

    async def invoke(self, case: EvaluationCase, correlation_id: str) -> ApplicationOutput: ...


def coerce_output(value: Any) -> ApplicationOutput:
    """Accepts what a function naturally returns: text, a dict in the output shape, or an ApplicationOutput."""
    if isinstance(value, ApplicationOutput):
        output = value
    elif isinstance(value, str):
        output = ApplicationOutput(answer=value)
    elif isinstance(value, dict):
        output = ApplicationOutput.model_validate(value)
    else:
        raise ApplicationCallError(f"application returned {type(value).__name__}; expected text or an object")
    size = len(json.dumps(output.model_dump(mode="json"), default=str))
    if size > LIMITS.max_output_bytes:
        raise ApplicationCallError(f"application output is {size} bytes, above the {LIMITS.max_output_bytes} limit")
    return output
