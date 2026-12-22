"""General response checks: exact match, assertions, structured output, required points."""

import json
import re
from typing import Any, ClassVar

import jsonschema
from pydantic import Field

from evalops.domain.datasets import Assertion, CaseField, EvaluationCase
from evalops.domain.evaluation import ApplicationOutput, Evidence, MetricResult
from evalops.evaluation.engine.base import EvaluationContext, Evaluator, EvaluatorConfig
from evalops.evaluation.engine.registry import register
from evalops.evaluation.metrics._text import contains, normalize


class ExactMatchConfig(EvaluatorConfig):
    ignore_punctuation: bool = True


@register
class ExactMatch(Evaluator[ExactMatchConfig]):
    name = "general.exact_match"
    version = "1.0.0"
    requires = frozenset({CaseField.REFERENCE_ANSWER})
    metrics = ("general.exact_match",)
    description = "The answer equals the reference answer after case and whitespace normalisation."
    config_model = ExactMatchConfig

    async def evaluate(
        self, case: EvaluationCase, output: ApplicationOutput, _: EvaluationContext
    ) -> list[MetricResult]:
        expected = normalize(case.reference.answer or "", punctuation=self.config.ignore_punctuation)
        actual = normalize(output.answer or "", punctuation=self.config.ignore_punctuation)
        matched = expected == actual
        return [self.scored(self.metrics[0], 1.0 if matched else 0.0, "matches" if matched else "differs")]


def _check_assertion(assertion: Assertion, text: str) -> bool:
    value = str(assertion.value)
    flags = 0 if assertion.case_sensitive else re.IGNORECASE
    haystack, needle = (text, value) if assertion.case_sensitive else (text.casefold(), value.casefold())
    checks = {
        "equals": lambda: haystack.strip() == needle.strip(),
        "contains": lambda: needle in haystack,
        "not_contains": lambda: needle not in haystack,
        "regex": lambda: re.search(value, text, flags) is not None,
        "not_regex": lambda: re.search(value, text, flags) is None,
        "max_length": lambda: len(text) <= int(assertion.value),
    }
    return checks[assertion.kind]()


class AssertionsConfig(EvaluatorConfig):
    assertions: list[Assertion] = Field(default_factory=list)


@register
class Assertions(Evaluator[AssertionsConfig]):
    name = "general.assertions"
    version = "1.0.0"
    metrics = ("general.assertions",)
    description = "Share of assertions (from the case and the suite) that hold on the answer."
    config_model = AssertionsConfig

    async def evaluate(
        self, case: EvaluationCase, output: ApplicationOutput, _: EvaluationContext
    ) -> list[MetricResult]:
        assertions = [*self.config.assertions, *case.expectations.assertions]
        if not assertions:
            return [self.skipped(self.metrics[0], "no assertions for this case")]
        text = output.text()
        failed = [assertion for assertion in assertions if not _check_assertion(assertion, text)]
        evidence = [Evidence(kind="assertion", reference=item.kind, detail=str(item.value)) for item in failed]
        score = 1 - len(failed) / len(assertions)
        return [self.scored(self.metrics[0], score, f"{len(failed)} of {len(assertions)} failed", evidence)]


class StructuredOutputConfig(EvaluatorConfig):
    output_schema: dict[str, Any] | None = None


def _structured(output: ApplicationOutput) -> Any:
    if output.structured is not None:
        return output.structured
    return json.loads(output.answer or "")


@register
class StructuredOutput(Evaluator[StructuredOutputConfig]):
    name = "general.structured_output"
    version = "1.0.0"
    metrics = ("general.structured_output",)
    description = "The output is JSON and validates against the case's or the suite's JSON Schema."
    config_model = StructuredOutputConfig

    async def evaluate(
        self, case: EvaluationCase, output: ApplicationOutput, _: EvaluationContext
    ) -> list[MetricResult]:
        schema = case.expectations.output_schema or self.config.output_schema
        if schema is None:
            return [self.skipped(self.metrics[0], "no output schema")]
        try:
            jsonschema.validate(_structured(output), schema)
        except json.JSONDecodeError:
            return [self.scored(self.metrics[0], 0.0, "output is not JSON")]
        except jsonschema.ValidationError as exc:
            path = "/".join(map(str, exc.absolute_path)) or "$"
            evidence = [Evidence(kind="schema", reference=path, detail=exc.message)]
            return [self.scored(self.metrics[0], 0.0, "output does not match the schema", evidence)]
        return [self.scored(self.metrics[0], 1.0, "valid")]


@register
class RequiredPoints(Evaluator[EvaluatorConfig]):
    name = "general.required_points"
    version = "1.0.0"
    requires = frozenset({CaseField.REQUIRED_POINTS})
    metrics = ("general.required_points",)
    description = "Share of the reference's required points that appear in the answer (literal match)."
    supports_partial: ClassVar[bool] = True

    async def evaluate(
        self, case: EvaluationCase, output: ApplicationOutput, _: EvaluationContext
    ) -> list[MetricResult]:
        points = case.reference.required_points
        missing = [point for point in points if not contains(output.answer or "", point)]
        evidence = [Evidence(kind="missing_point", reference=point) for point in missing]
        score = 1 - len(missing) / len(points)
        return [self.scored(self.metrics[0], score, f"{len(points) - len(missing)} of {len(points)} present", evidence)]
