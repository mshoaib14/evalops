"""The suite file for local and CI runs (YAML). Paths are relative to the file."""

from pathlib import Path
from typing import Annotated, Any, Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from evalops.adapters.http import HttpApplicationConfig
from evalops.core.errors import InvalidInputError
from evalops.domain.experiments import SideEffects
from evalops.domain.gates import GateDefinition
from evalops.evaluation.judges.config import JudgeConfig


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class HttpTarget(_Strict):
    kind: Literal["http"]
    http: HttpApplicationConfig


class PythonTarget(_Strict):
    kind: Literal["python"]
    target: str = Field(description="module:function")
    side_effects: SideEffects = SideEffects.NONE


class RecordedTarget(_Strict):
    kind: Literal["recorded"]
    path: str


ApplicationTarget = Annotated[HttpTarget | PythonTarget | RecordedTarget, Field(discriminator="kind")]


class EvaluatorEntry(_Strict):
    name: str
    version: str | None = None
    config: dict[str, Any] = Field(default_factory=dict)


class JudgeEntry(_Strict):
    config: JudgeConfig
    recordings: str | None = None
    record: bool = Field(default=False, description="Append live replies to the recordings file.")
    budget_tokens: int | None = Field(default=None, ge=1)


class EmbedderEntry(_Strict):
    base_url: str
    model: str
    credential: str | None = None


class SuiteFile(_Strict):
    name: str
    dataset: str
    application: ApplicationTarget
    evaluators: list[EvaluatorEntry] = Field(min_length=1)
    judge: JudgeEntry | None = None
    embedder: EmbedderEntry | None = None
    concurrency: int = Field(default=4, ge=1, le=64)
    gate: GateDefinition | None = None
    baseline: str | None = None


def load_suite(path: Path) -> SuiteFile:
    try:
        raw = yaml.safe_load(path.read_text(encoding="utf-8"))
        return SuiteFile.model_validate(raw)
    except (OSError, yaml.YAMLError) as exc:
        raise InvalidInputError(f"cannot read suite file {path.name}: {exc}") from exc
    except ValidationError as exc:
        raise InvalidInputError(f"suite file {path.name} is invalid", details={"errors": exc.errors()}) from exc
