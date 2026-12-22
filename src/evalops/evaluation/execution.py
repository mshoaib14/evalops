"""Runs one case end to end: call the application, then the evaluators. Shared by local runs and workers."""

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from evalops.adapters.application import Application
from evalops.core.errors import CallTimeoutError, ErrorCategory, EvalOpsError
from evalops.domain.datasets import EvaluationCase
from evalops.domain.evaluation import ApplicationOutput
from evalops.domain.experiments import RunStatus, SideEffects
from evalops.evaluation.engine.base import EvaluationContext, Evaluator
from evalops.evaluation.engine.runner import evaluate_case
from evalops.evaluation.results import CaseResult

TRANSIENT_CATEGORIES = frozenset({ErrorCategory.APPLICATION, ErrorCategory.TIMEOUT, ErrorCategory.UNAVAILABLE})


@dataclass(frozen=True)
class CallFailure:
    status: RunStatus
    error: str
    transient: bool = False


def failure_status(error: EvalOpsError, side_effects: SideEffects) -> RunStatus:
    """A timed-out call to an application with unsafe side effects may have acted: its outcome is unknown."""
    if isinstance(error, CallTimeoutError) and not side_effects.retry_safe:
        return RunStatus.UNKNOWN_OUTCOME
    return RunStatus.FAILED


async def call_application(
    application: Application, case: EvaluationCase, correlation_id: str
) -> ApplicationOutput | CallFailure:
    try:
        return await application.invoke(case, correlation_id)
    except EvalOpsError as exc:
        status = failure_status(exc, application.side_effects)
        return CallFailure(status, f"{exc.category}: {exc.message}", exc.category in TRANSIENT_CATEGORIES)


async def run_case(
    application: Application,
    evaluators: Sequence[Evaluator[Any]],
    case: EvaluationCase,
    context: EvaluationContext,
    correlation_id: str,
) -> CaseResult:
    output = await call_application(application, case, correlation_id)
    if isinstance(output, CallFailure):
        return CaseResult(case_key=case.case_key, status=output.status, error=output.error, labels=case.labels)
    metrics = await evaluate_case(evaluators, case, output, context)
    return CaseResult(
        case_key=case.case_key, status=RunStatus.SUCCEEDED, metrics=metrics, output=output, labels=case.labels
    )
