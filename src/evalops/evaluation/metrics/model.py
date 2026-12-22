"""Model-based evaluators: rubric judges and semantic similarity.

A judge score is a measurement by a model, not ground truth. Each result names
the judge, its model and prompt version; calibration against people is kept
separately and can make a quality gate refuse an uncalibrated judge.
"""

import json
from typing import ClassVar

from pydantic import Field

from evalops.core.errors import JudgeError
from evalops.domain.datasets import EvaluationCase
from evalops.domain.evaluation import ApplicationOutput, EvaluatorKind, Evidence, MetricResult, ResultStatus
from evalops.evaluation.engine.base import EvaluationContext, Evaluator, EvaluatorConfig
from evalops.evaluation.engine.registry import register
from evalops.evaluation.judges.embeddings import cosine
from evalops.evaluation.judges.rubrics import RUBRICS, Rubric


def question_text(case: EvaluationCase) -> str:
    for key in ("question", "query", "prompt", "input", "message"):
        value = case.input.get(key)
        if isinstance(value, str):
            return value
    return json.dumps(case.input, sort_keys=True, default=str)


def context_text(case: EvaluationCase, output: ApplicationOutput) -> str:
    retrieved = [item.text for item in output.retrieved_items() if item.text]
    if retrieved:
        return "\n---\n".join(retrieved)
    return "\n---\n".join(document.text for document in case.context.documents if document.text)


def trajectory_text(output: ApplicationOutput) -> str:
    lines = [
        f"{index}. {call.name}({json.dumps(call.arguments, sort_keys=True, default=str)}) -> {call.status}"
        for index, call in enumerate(output.tool_calls(), start=1)
    ]
    return "\n".join(lines) or "(no tool calls)"


def judge_material(case: EvaluationCase, output: ApplicationOutput) -> dict[str, str]:
    material = {
        "question": question_text(case),
        "answer": output.answer or "",
        "reference": case.reference.answer or "",
        "required_points": "\n".join(f"- {point}" for point in case.reference.required_points),
        "context": context_text(case, output),
        "trajectory": trajectory_text(output),
    }
    return {name: value for name, value in material.items() if value}


class RubricConfig(EvaluatorConfig):
    pass_threshold: float = Field(default=0.7, ge=0, le=1)


class RubricEvaluator(Evaluator[RubricConfig]):
    kind = EvaluatorKind.MODEL
    config_model = RubricConfig
    rubric: ClassVar[Rubric]

    async def evaluate(
        self, case: EvaluationCase, output: ApplicationOutput, context: EvaluationContext
    ) -> list[MetricResult]:
        metric = self.metrics[0]
        material = judge_material(case, output)
        missing = [name for name in self.rubric.inputs if name not in material]
        if missing:
            return [self.skipped(metric, f"no {', '.join(missing)} to judge")]
        if context.judge is None:
            raise JudgeError("this evaluator needs a judge and none is configured")
        judgement = await context.judge.grade(self.rubric, material)
        verdict = judgement.verdict
        return [
            MetricResult(
                metric=metric,
                status=ResultStatus.PASSED if verdict.score >= self.config.pass_threshold else ResultStatus.FAILED,
                score=verdict.score,
                verdict=verdict.verdict,
                reason=verdict.reason,
                evidence=[Evidence(kind="judge_quote", reference=quote[:500]) for quote in verdict.evidence],
                provenance=self.provenance(
                    judge=context.judge.config.key,
                    model=judgement.model or context.judge.config.model,
                    prompt_version=f"{context.judge.prompt_version}/{self.rubric.name}@{self.rubric.version}",
                ),
                judge_tokens=judgement.tokens,
                judge_confidence=verdict.confidence,
            )
        ]


def _rubric_evaluator(rubric_name: str, description: str) -> type[RubricEvaluator]:
    rubric = RUBRICS[rubric_name]
    attributes = {
        "name": f"model.{rubric_name}",
        "version": "1.0.0",
        "metrics": (f"model.{rubric_name}",),
        "description": description,
        "rubric": rubric,
    }
    return register(type(f"{rubric_name.title().replace('_', '')}Judge", (RubricEvaluator,), attributes))


Correctness = _rubric_evaluator("correctness", "Judge: does the answer agree with the reference answer?")
AnswerRelevancy = _rubric_evaluator("answer_relevancy", "Judge: does the answer address the question?")
Completeness = _rubric_evaluator("completeness", "Judge: share of required points the answer covers.")
Faithfulness = _rubric_evaluator("faithfulness", "Judge: share of claims supported by the context.")
ContextRelevance = _rubric_evaluator("context_relevance", "Judge: how useful the retrieved context is.")
ContextUtilization = _rubric_evaluator("context_utilization", "Judge: whether the answer used the context.")
TaskCompletion = _rubric_evaluator("task_completion", "Judge: whether the agent completed the task.")
InstructionAdherence = _rubric_evaluator("instruction_adherence", "Judge: whether explicit instructions were met.")
TrajectoryQuality = _rubric_evaluator("trajectory_quality", "Judge: whether the tool-call sequence was sound.")


class SimilarityConfig(EvaluatorConfig):
    pass_threshold: float = Field(default=0.85, ge=0, le=1)


@register
class SemanticSimilarity(Evaluator[SimilarityConfig]):
    name = "model.semantic_similarity"
    version = "1.0.0"
    kind = EvaluatorKind.MODEL
    metrics = ("model.semantic_similarity",)
    description = "Cosine similarity of answer and reference embeddings. Similar wording is not proof of correctness."
    config_model = SimilarityConfig

    async def evaluate(
        self, case: EvaluationCase, output: ApplicationOutput, context: EvaluationContext
    ) -> list[MetricResult]:
        metric = self.metrics[0]
        if not case.reference.answer or not output.answer:
            return [self.skipped(metric, "needs a reference answer and an answer")]
        if context.embedder is None:
            raise JudgeError("semantic similarity needs an embedding provider and none is configured")
        reference, answer = await context.embedder.embed([case.reference.answer, output.answer])
        score = max(0.0, cosine(reference, answer))
        result = self.scored(metric, score, f"cosine similarity {score:.3f}")
        return [result.model_copy(update={"provenance": self.provenance(model=context.embedder.model)})]
