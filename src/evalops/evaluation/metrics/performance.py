"""Latency, token and cost measurements per case."""

from pydantic import Field

from evalops.domain.datasets import EvaluationCase
from evalops.domain.evaluation import ApplicationOutput, MetricResult, ResultStatus
from evalops.evaluation.engine.base import EvaluationContext, Evaluator, EvaluatorConfig
from evalops.evaluation.engine.registry import register


class PerformanceConfig(EvaluatorConfig):
    max_latency_ms: float | None = Field(default=None, gt=0)
    max_total_tokens: int | None = Field(default=None, gt=0)


def token_usage(output: ApplicationOutput) -> tuple[int | None, int | None]:
    if output.input_tokens is not None or output.output_tokens is not None:
        return output.input_tokens, output.output_tokens
    if output.trace is not None:
        return output.trace.token_usage()
    return None, None


def estimated_cost(output: ApplicationOutput, prices: dict[str, tuple[float, float]]) -> float | None:
    """Cost from token counts and the operator's price table (USD per million tokens). None when unpriced."""
    tokens_in, tokens_out = token_usage(output)
    price = prices.get(output.model or "")
    if price is None or tokens_in is None or tokens_out is None:
        return None
    return (tokens_in * price[0] + tokens_out * price[1]) / 1_000_000


@register
class Performance(Evaluator[PerformanceConfig]):
    name = "performance.usage"
    version = "1.0.0"
    metrics = ("performance.latency_ms", "performance.total_tokens", "performance.cost_usd")
    description = "Latency, total tokens and estimated cost (from the operator's price table, when priced)."
    config_model = PerformanceConfig

    async def evaluate(
        self, _: EvaluationCase, output: ApplicationOutput, context: EvaluationContext
    ) -> list[MetricResult]:
        tokens_in, tokens_out = token_usage(output)
        total = None if tokens_in is None and tokens_out is None else (tokens_in or 0) + (tokens_out or 0)
        cost = estimated_cost(output, context.prices)
        return [
            self._measured("performance.latency_ms", output.latency_ms, self.config.max_latency_ms),
            self._measured("performance.total_tokens", total, self.config.max_total_tokens),
            self._measured("performance.cost_usd", cost, None, missing_reason="not priced"),
        ]

    def _measured(
        self, metric: str, value: float | None, limit: float | None, missing_reason: str = "not reported"
    ) -> MetricResult:
        if value is None:
            return self.skipped(metric, missing_reason)
        within = limit is None or value <= limit
        reason = f"{value:g}" + (f" (limit {limit:g})" if limit is not None else "")
        return MetricResult(
            metric=metric,
            status=ResultStatus.PASSED if within else ResultStatus.FAILED,
            value=float(value),
            reason=reason,
            provenance=self.provenance(),
        )
