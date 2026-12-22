"""Small builders shared by the tests."""

from typing import Any

from evalops.domain.datasets import EvaluationCase
from evalops.domain.evaluation import ApplicationOutput, MetricResult, Provenance, ResultStatus
from evalops.domain.experiments import RunStatus
from evalops.domain.traces import Span, SpanKind, ToolCall, Trace
from evalops.evaluation.engine.base import EvaluationContext
from evalops.evaluation.engine.registry import build
from evalops.evaluation.engine.runner import run_evaluator
from evalops.evaluation.results import CaseResult, EvaluatorRef, ResultSet

PROVENANCE = Provenance(evaluator="test", evaluator_version="1.0.0")


def case(key: str = "c1", **fields: Any) -> EvaluationCase:
    return EvaluationCase.model_validate({"case_key": key, "input": {"question": "q"}, **fields})


def tool_trace(*calls: ToolCall) -> Trace:
    spans = [Span(span_id=str(i), kind=SpanKind.TOOL, name=call.name, tool=call) for i, call in enumerate(calls)]
    return Trace(trace_id="t1", spans=spans)


async def evaluate(
    name: str, subject: EvaluationCase, output: ApplicationOutput, config: dict[str, Any] | None = None
) -> dict[str, MetricResult]:
    evaluator = build(name, None, config)
    results = await run_evaluator(evaluator, subject, output, EvaluationContext())
    return {result.metric: result for result in results}


def metric(name: str, score: float | None, status: ResultStatus | None = None) -> MetricResult:
    if status is None:
        status = ResultStatus.PASSED if (score or 0) >= 1 else ResultStatus.FAILED
    return MetricResult(metric=name, status=status, score=score, provenance=PROVENANCE)


def result_set(
    scores: dict[str, dict[str, float | None]],
    *,
    name: str = "run",
    checksum: str = "abc",
    evaluators: list[EvaluatorRef] | None = None,
    statuses: dict[str, RunStatus] | None = None,
) -> ResultSet:
    statuses = statuses or {}
    cases = [
        CaseResult(
            case_key=key,
            status=statuses.get(key, RunStatus.SUCCEEDED),
            metrics=[
                metric(name, value, None if value is not None else ResultStatus.SKIPPED) for name, value in m.items()
            ],
        )
        for key, m in scores.items()
    ]
    refs = evaluators if evaluators is not None else [EvaluatorRef(name="rag.retrieval", version="1.0.0")]
    return ResultSet(name=name, dataset_checksum=checksum, evaluators=refs, cases=cases)


def uniform(metric_name: str, values: list[float]) -> dict[str, dict[str, float | None]]:
    return {f"case-{i:03d}": {metric_name: value} for i, value in enumerate(values)}
