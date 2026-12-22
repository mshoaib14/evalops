"""Runs a list of evaluators on one case. One evaluator failing never hides another's results."""

import logging
from collections.abc import Sequence
from typing import Any

from evalops.core.errors import ErrorCategory, EvalOpsError
from evalops.domain.datasets import EvaluationCase, has_field
from evalops.domain.evaluation import ApplicationOutput, MetricResult
from evalops.evaluation.engine.base import EvaluationContext, Evaluator

logger = logging.getLogger(__name__)


def missing_fields(evaluator: Evaluator[Any], case: EvaluationCase) -> list[str]:
    return [field.value for field in evaluator.requires if not has_field(case, field)]


async def run_evaluator(
    evaluator: Evaluator[Any], case: EvaluationCase, output: ApplicationOutput, context: EvaluationContext
) -> list[MetricResult]:
    missing = missing_fields(evaluator, case)
    if missing:
        reason = f"case has no {', '.join(missing)}"
        return [evaluator.skipped(metric, reason) for metric in evaluator.metrics]
    try:
        return await evaluator.evaluate(case, output, context)
    except EvalOpsError as exc:
        return [evaluator.errored(metric, exc.message, exc.category.value) for metric in evaluator.metrics]
    except Exception as exc:
        logger.exception("evaluator crashed", extra={"evaluator": evaluator.name, "case": case.case_key})
        reason = f"evaluator raised {type(exc).__name__}"
        return [evaluator.errored(metric, reason, ErrorCategory.EVALUATOR.value) for metric in evaluator.metrics]


async def evaluate_case(
    evaluators: Sequence[Evaluator[Any]],
    case: EvaluationCase,
    output: ApplicationOutput,
    context: EvaluationContext,
) -> list[MetricResult]:
    results: list[MetricResult] = []
    for evaluator in evaluators:
        results.extend(await run_evaluator(evaluator, case, output, context))
    return results
