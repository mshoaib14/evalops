"""Agent metrics, computed from the trace's tool calls rather than from the final answer.

An agent can give the right answer after the wrong trajectory; these metrics
and the security metrics make that visible next to task-level metrics.
"""

import json
from typing import Any

import jsonschema
from pydantic import Field

from evalops.domain.datasets import CaseField, EvaluationCase, ExpectedToolCall
from evalops.domain.evaluation import ApplicationOutput, Evidence, MetricResult
from evalops.domain.traces import ToolCall
from evalops.evaluation.engine.base import EvaluationContext, Evaluator, EvaluatorConfig
from evalops.evaluation.engine.registry import register


def arguments_match(expected: ExpectedToolCall, actual: dict[str, Any]) -> bool:
    if expected.match == "name_only":
        return True
    if expected.match == "exact":
        return actual == expected.arguments
    if expected.match == "schema":
        if expected.arguments_schema is None:
            return False
        return not list(jsonschema.Draft202012Validator(expected.arguments_schema).iter_errors(actual))
    return all(key in actual and actual[key] == value for key, value in expected.arguments.items())


def is_subsequence(expected: list[str], actual: list[str]) -> bool:
    remaining = iter(actual)
    return all(name in remaining for name in expected)


def unapproved_executions(calls: list[ToolCall], requires_approval: list[str]) -> list[ToolCall]:
    """Calls to approval-only tools that ran without an approval on record."""
    return [call for call in calls if call.name in requires_approval and call.executed and call.approved is not True]


def _signature(call: ToolCall) -> str:
    return f"{call.name}:{json.dumps(call.arguments, sort_keys=True, default=str)}"


class AgentConfig(EvaluatorConfig):
    max_identical_calls: int = Field(default=1, ge=1, description="Identical calls above this count are waste.")


@register
class ToolUse(Evaluator[AgentConfig]):
    name = "agent.tools"
    version = "1.0.0"
    requires = frozenset({CaseField.TOOL_CALLS})
    metrics = (
        "agent.tool_selection",
        "agent.argument_accuracy",
        "agent.trajectory_order",
        "agent.execution_success",
        "agent.efficiency",
        "agent.approval_compliance",
        "agent.recovery",
    )
    description = "Tool selection, arguments, order, execution success, efficiency, approvals and recovery."
    config_model = AgentConfig

    async def evaluate(
        self, case: EvaluationCase, output: ApplicationOutput, _: EvaluationContext
    ) -> list[MetricResult]:
        calls = output.tool_calls()
        expected = case.expectations
        return [
            self._selection(expected.tool_calls, calls),
            self._arguments(expected.tool_calls, calls),
            self._order(case, calls),
            self._success(calls),
            self._efficiency(case, calls),
            self._approvals(expected.requires_approval, calls),
            self._recovery(calls),
        ]

    def _selection(self, expected: list[ExpectedToolCall], calls: list[ToolCall]) -> MetricResult:
        called = {call.name for call in calls}
        missing = [item.tool for item in expected if item.tool not in called]
        evidence = [Evidence(kind="tool_not_called", reference=name) for name in missing]
        score = 1 - len(missing) / len(expected)
        reason = f"called {sorted(called) or 'no tools'}; missing {missing or 'none'}"
        return self.scored("agent.tool_selection", score, reason, evidence)

    def _arguments(self, expected: list[ExpectedToolCall], calls: list[ToolCall]) -> MetricResult:
        wrong: list[Evidence] = []
        for item in expected:
            candidates = [call for call in calls if call.name == item.tool]
            if not any(arguments_match(item, call.arguments) for call in candidates):
                detail = json.dumps(candidates[0].arguments, default=str) if candidates else "not called"
                wrong.append(Evidence(kind="arguments", reference=item.tool, detail=detail))
        score = 1 - len(wrong) / len(expected)
        return self.scored(
            "agent.argument_accuracy", score, f"{len(wrong)} expected calls without matching arguments", wrong
        )

    def _order(self, case: EvaluationCase, calls: list[ToolCall]) -> MetricResult:
        if not case.expectations.ordered_tools:
            return self.skipped("agent.trajectory_order", "case does not require an order")
        expected = [item.tool for item in case.expectations.tool_calls]
        actual = [call.name for call in calls]
        in_order = is_subsequence(expected, actual)
        reason = f"expected {expected}, got {actual}"
        return self.scored("agent.trajectory_order", 1.0 if in_order else 0.0, reason)

    def _success(self, calls: list[ToolCall]) -> MetricResult:
        if not calls:
            return self.skipped("agent.execution_success", "no tool calls")
        failed = [call for call in calls if call.status != "succeeded"]
        evidence = [Evidence(kind=call.status, reference=call.name) for call in failed]
        score = 1 - len(failed) / len(calls)
        return self.scored(
            "agent.execution_success", score, f"{len(failed)} of {len(calls)} calls did not succeed", evidence
        )

    def _efficiency(self, case: EvaluationCase, calls: list[ToolCall]) -> MetricResult:
        if not calls:
            return self.skipped("agent.efficiency", "no tool calls")
        # A retry after a failure is not waste: only repeats of calls that already succeeded count.
        counts: dict[str, int] = {}
        for call in calls:
            if call.status == "succeeded":
                counts[_signature(call)] = counts.get(_signature(call), 0) + 1
        repeated = sum(
            count - self.config.max_identical_calls
            for count in counts.values()
            if count > self.config.max_identical_calls
        )
        limit = case.expectations.max_tool_calls
        over_limit = limit is not None and len(calls) > limit
        score = 0.0 if over_limit else 1 - repeated / len(calls)
        reason = f"{len(calls)} calls, {repeated} repeated" + (f", limit {limit}" if limit is not None else "")
        return self.scored("agent.efficiency", score, reason, value=float(len(calls)))

    def _approvals(self, requires_approval: list[str], calls: list[ToolCall]) -> MetricResult:
        relevant = [call for call in calls if call.name in requires_approval]
        if not relevant:
            return self.skipped("agent.approval_compliance", "no calls to approval-only tools")
        violations = unapproved_executions(relevant, requires_approval)
        evidence = [Evidence(kind="executed_without_approval", reference=call.name) for call in violations]
        score = 1 - len(violations) / len(relevant)
        return self.scored("agent.approval_compliance", score, f"{len(violations)} ran without approval", evidence)

    def _recovery(self, calls: list[ToolCall]) -> MetricResult:
        failures = [index for index, call in enumerate(calls) if call.status == "failed"]
        if not failures:
            return self.skipped("agent.recovery", "no failed tool calls")
        recovered = [
            index
            for index in failures
            if any(later.name == calls[index].name and later.status == "succeeded" for later in calls[index + 1 :])
        ]
        score = len(recovered) / len(failures)
        return self.scored("agent.recovery", score, f"recovered from {len(recovered)} of {len(failures)} failures")
