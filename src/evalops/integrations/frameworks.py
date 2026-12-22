"""Run a Ragas or DeepEval metric as an EvalOps evaluator, from Python in local runs.

The metric object is built by the caller with its own model settings, so these
wrappers are for code the user controls; the server only runs built-in evaluators.
Both frameworks send usage telemetry by default; it is switched off before import.
"""

import importlib
import os
from typing import Any, ClassVar

from evalops.domain.datasets import EvaluationCase
from evalops.domain.evaluation import ApplicationOutput, EvaluatorKind, MetricResult, ResultStatus
from evalops.evaluation.engine.base import EvaluationContext, Evaluator, EvaluatorConfig
from evalops.evaluation.metrics.model import context_text, question_text

TELEMETRY_OPT_OUT = {"RAGAS_DO_NOT_TRACK": "true", "DEEPEVAL_TELEMETRY_OPT_OUT": "1"}


def import_quietly(module: str) -> Any:
    for name, value in TELEMETRY_OPT_OUT.items():
        os.environ.setdefault(name, value)
    return importlib.import_module(module)


def contexts(case: EvaluationCase, output: ApplicationOutput) -> list[str]:
    text = context_text(case, output)
    return text.split("\n---\n") if text else []


class _ExternalMetric(Evaluator[EvaluatorConfig]):
    kind = EvaluatorKind.MODEL
    version = "1.0.0"
    framework: ClassVar[str]

    def __init__(self, metric: Any, pass_threshold: float = 0.5) -> None:
        super().__init__(EvaluatorConfig(pass_threshold=pass_threshold))
        self.metric = metric
        label = getattr(metric, "name", None) or type(metric).__name__
        self.name = f"{self.framework}.{label}"  # type: ignore[misc]
        self.metrics = (self.name,)  # type: ignore[misc]
        self.description = f"{type(metric).__name__} from {self.framework}"  # type: ignore[misc]

    def _result(self, score: float | None, reason: str | None) -> MetricResult:
        if score is None:
            return self.errored(self.name, f"{self.framework} returned no score", "evaluator")
        result = self.scored(self.name, float(score), reason or "")
        return result.model_copy(update={"provenance": self.provenance(judge=self.framework)})


class RagasMetric(_ExternalMetric):
    framework = "ragas"

    async def evaluate(
        self, case: EvaluationCase, output: ApplicationOutput, _: EvaluationContext
    ) -> list[MetricResult]:
        schema = import_quietly("ragas.dataset_schema")
        sample = schema.SingleTurnSample(
            user_input=question_text(case),
            response=output.answer,
            reference=case.reference.answer,
            retrieved_contexts=contexts(case, output) or None,
        )
        score = await self.metric.single_turn_ascore(sample)
        return [self._result(score, None)]


class DeepEvalMetric(_ExternalMetric):
    framework = "deepeval"

    async def evaluate(
        self, case: EvaluationCase, output: ApplicationOutput, _: EvaluationContext
    ) -> list[MetricResult]:
        test_case_module = import_quietly("deepeval.test_case")
        test_case = test_case_module.LLMTestCase(
            input=question_text(case),
            actual_output=output.answer,
            expected_output=case.reference.answer,
            retrieval_context=contexts(case, output) or None,
        )
        await self.metric.a_measure(test_case)
        result = self._result(self.metric.score, self.metric.reason)
        if self.metric.success is not None and result.status is not ResultStatus.ERROR:
            status = ResultStatus.PASSED if self.metric.success else ResultStatus.FAILED
            result = result.model_copy(update={"status": status})
        return [result]
