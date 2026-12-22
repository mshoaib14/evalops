"""Outputs collected earlier (for example from production logs), one JSON object per line."""

import json
from pathlib import Path

from evalops.adapters.application import coerce_output
from evalops.core.errors import ApplicationCallError, InvalidInputError
from evalops.domain.datasets import EvaluationCase
from evalops.domain.evaluation import ApplicationOutput
from evalops.domain.experiments import SideEffects


class RecordedOutputs:
    side_effects = SideEffects.NONE

    def __init__(self, outputs: dict[str, ApplicationOutput]) -> None:
        self._outputs = outputs

    @classmethod
    def from_file(cls, path: Path) -> "RecordedOutputs":
        outputs: dict[str, ApplicationOutput] = {}
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
            if not line.strip():
                continue
            try:
                row = json.loads(line)
                outputs[row["case_key"]] = coerce_output(row["output"])
            except (ValueError, KeyError) as exc:
                raise InvalidInputError(f"{path.name} line {number}: expected case_key and output") from exc
        return cls(outputs)

    async def invoke(self, case: EvaluationCase, correlation_id: str) -> ApplicationOutput:
        output = self._outputs.get(case.case_key)
        if output is None:
            raise ApplicationCallError(f"no recorded output for case '{case.case_key}'")
        return output
