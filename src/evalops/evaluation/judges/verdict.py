"""Strict parsing of judge replies. Free text is never accepted as a verdict."""

import json
import re

from pydantic import BaseModel, Field, ValidationError

_FENCE = re.compile(r"^```(?:json)?\s*|\s*```$")


class JudgeVerdict(BaseModel):
    score: float = Field(ge=0, le=1)
    verdict: str
    reason: str = Field(max_length=2000)
    evidence: list[str] = Field(default_factory=list, max_length=20)
    confidence: float | None = Field(default=None, ge=0, le=1)


class VerdictFormatError(ValueError):
    pass


def _json_object(text: str) -> object:
    cleaned = _FENCE.sub("", text.strip())
    start, end = cleaned.find("{"), cleaned.rfind("}")
    if start < 0 or end < start:
        raise VerdictFormatError("no JSON object in the reply")
    try:
        return json.loads(cleaned[start : end + 1])
    except json.JSONDecodeError as exc:
        raise VerdictFormatError(f"invalid JSON ({exc.msg})") from exc


def parse_verdict(text: str, allowed: tuple[str, ...]) -> JudgeVerdict:
    try:
        verdict = JudgeVerdict.model_validate(_json_object(text))
    except ValidationError as exc:
        fields = ", ".join(".".join(map(str, error["loc"])) for error in exc.errors())
        raise VerdictFormatError(f"fields do not match the schema ({fields})") from exc
    normalized = verdict.verdict.strip().upper()
    if normalized not in allowed:
        raise VerdictFormatError(f"verdict '{verdict.verdict}' is not one of {', '.join(allowed)}")
    return verdict.model_copy(update={"verdict": normalized})
