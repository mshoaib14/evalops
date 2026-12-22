"""Reads datasets from JSONL files, with the same limits as the API import."""

import json
from pathlib import Path

from pydantic import ValidationError

from evalops.core.constants import LIMITS
from evalops.core.errors import InvalidInputError
from evalops.domain.datasets import EvaluationCase


def parse_case(line: str, number: int) -> EvaluationCase:
    if len(line.encode()) > LIMITS.max_case_bytes:
        raise InvalidInputError(f"line {number}: case is larger than {LIMITS.max_case_bytes} bytes")
    try:
        return EvaluationCase.model_validate(json.loads(line))
    except (ValueError, ValidationError) as exc:
        raise InvalidInputError(f"line {number}: not a valid case ({exc})") from exc


def parse_jsonl(text: str) -> list[EvaluationCase]:
    cases = [parse_case(line, number) for number, line in enumerate(text.splitlines(), start=1) if line.strip()]
    if len(cases) > LIMITS.max_cases_per_import:
        raise InvalidInputError(f"{len(cases)} cases, above the {LIMITS.max_cases_per_import} limit")
    keys = [case.case_key for case in cases]
    duplicates = sorted({key for key in keys if keys.count(key) > 1})
    if duplicates:
        raise InvalidInputError(f"duplicate case keys: {duplicates[:10]}")
    return cases


def load_jsonl(path: Path) -> list[EvaluationCase]:
    try:
        return parse_jsonl(path.read_text(encoding="utf-8"))
    except OSError as exc:
        raise InvalidInputError(f"cannot read dataset {path.name}") from exc
