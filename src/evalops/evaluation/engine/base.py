"""The evaluator contract.

An evaluator reads one case and the application's output and returns one
result per metric it owns. It never reads settings or the database: anything
it needs (a judge, the budget) comes in through ``EvaluationContext``.
"""

from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, ClassVar

from pydantic import BaseModel, ConfigDict, Field

from evalops.domain.datasets import CaseField, EvaluationCase
from evalops.domain.evaluation import ApplicationOutput, EvaluatorKind, Evidence, MetricResult, Provenance, ResultStatus

if TYPE_CHECKING:
    from evalops.evaluation.judges.embeddings import Embedder
    from evalops.evaluation.judges.judge import Judge


class EvaluatorConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    pass_threshold: float = Field(
        default=1.0, ge=0, le=1, description="A case passes a scored metric at or above this score."
    )


@dataclass
class EvaluationContext:
    judge: "Judge | None" = None
    embedder: "Embedder | None" = None
    prices: dict[str, tuple[float, float]] = field(default_factory=dict)


class Evaluator[ConfigT: EvaluatorConfig]:
    name: ClassVar[str]
    version: ClassVar[str]
    kind: ClassVar[EvaluatorKind] = EvaluatorKind.DETERMINISTIC
    requires: ClassVar[frozenset[CaseField]] = frozenset()
    metrics: ClassVar[tuple[str, ...]]
    description: ClassVar[str]
    config_model: ClassVar[type[EvaluatorConfig]] = EvaluatorConfig

    def __init__(self, config: ConfigT) -> None:
        self.config = config

    @classmethod
    def from_config(cls, raw: dict[str, Any] | None) -> "Evaluator[Any]":
        config: Any = cls.config_model.model_validate(raw or {})
        return cls(config)

    async def evaluate(
        self, case: EvaluationCase, output: ApplicationOutput, context: EvaluationContext
    ) -> list[MetricResult]:
        raise NotImplementedError

    # Helpers shared by every evaluator.

    def provenance(self, **judge: str | None) -> Provenance:
        return Provenance(evaluator=self.name, evaluator_version=self.version, **judge)

    def scored(
        self,
        metric: str,
        score: float,
        reason: str,
        evidence: Sequence[Evidence] = (),
        value: float | None = None,
    ) -> MetricResult:
        status = ResultStatus.PASSED if score >= self.config.pass_threshold else ResultStatus.FAILED
        return MetricResult(
            metric=metric,
            status=status,
            score=round(score, 6),
            value=value,
            reason=reason,
            evidence=list(evidence),
            provenance=self.provenance(),
        )

    def counted(self, metric: str, count: int, reason: str, evidence: Sequence[Evidence] = ()) -> MetricResult:
        """A violation count: zero passes, anything else fails."""
        status = ResultStatus.PASSED if count == 0 else ResultStatus.FAILED
        return MetricResult(
            metric=metric,
            status=status,
            score=1.0 if count == 0 else 0.0,
            value=float(count),
            reason=reason,
            evidence=list(evidence),
            provenance=self.provenance(),
        )

    def skipped(self, metric: str, reason: str) -> MetricResult:
        return MetricResult(metric=metric, status=ResultStatus.SKIPPED, reason=reason, provenance=self.provenance())

    def errored(self, metric: str, reason: str, category: str) -> MetricResult:
        return MetricResult(
            metric=metric,
            status=ResultStatus.ERROR,
            reason=reason,
            provenance=self.provenance(),
            error_category=category,
        )
