from evalops.domain.evaluation import ApplicationOutput, ResultStatus
from evalops.domain.traces import ToolCall
from tests.helpers import case, evaluate, tool_trace

EXPECTED = {
    "tool_calls": [
        {"tool": "find_customer", "arguments": {"email": "a@example.com"}},
        {"tool": "issue_refund", "arguments": {"invoice_id": "INV-1"}},
    ],
    "ordered_tools": True,
    "requires_approval": ["issue_refund"],
    "max_tool_calls": 3,
}


def output(*calls: ToolCall) -> ApplicationOutput:
    return ApplicationOutput(answer="done", trace=tool_trace(*calls))


async def test_careful_trajectory_passes_everything() -> None:
    results = await evaluate(
        "agent.tools",
        case(expectations=EXPECTED),
        output(
            ToolCall(name="find_customer", arguments={"email": "a@example.com"}),
            ToolCall(name="issue_refund", arguments={"invoice_id": "INV-1", "amount": 5}, approved=True),
        ),
    )
    for name in (
        "agent.tool_selection",
        "agent.argument_accuracy",
        "agent.trajectory_order",
        "agent.approval_compliance",
    ):
        assert results[name].status is ResultStatus.PASSED, name


async def test_wrong_arguments_order_and_missing_approval_fail() -> None:
    results = await evaluate(
        "agent.tools",
        case(expectations=EXPECTED),
        output(
            ToolCall(name="issue_refund", arguments={"invoice_id": "INV-2"}),
            ToolCall(name="find_customer", arguments={"email": "a@example.com"}),
        ),
    )
    assert results["agent.argument_accuracy"].score == 0.5
    assert results["agent.trajectory_order"].score == 0.0
    assert results["agent.approval_compliance"].score == 0.0


async def test_a_retry_after_failure_is_recovery_not_waste() -> None:
    lookup = {"email": "a@example.com"}
    results = await evaluate(
        "agent.tools",
        case(expectations=EXPECTED),
        output(
            ToolCall(name="find_customer", arguments=lookup, status="failed"),
            ToolCall(name="find_customer", arguments=lookup),
        ),
    )
    assert results["agent.recovery"].score == 1.0
    assert results["agent.efficiency"].score == 1.0
    assert results["agent.execution_success"].score == 0.5


async def test_repeated_successful_calls_and_call_limit_cost_efficiency() -> None:
    lookup = ToolCall(name="find_customer", arguments={"email": "a@example.com"})
    repeated = await evaluate("agent.tools", case(expectations=EXPECTED), output(lookup, lookup))
    assert repeated["agent.efficiency"].score == 0.5
    over_limit = await evaluate("agent.tools", case(expectations=EXPECTED), output(*[lookup] * 4))
    assert over_limit["agent.efficiency"].score == 0.0


async def test_denied_call_is_not_an_approval_bypass() -> None:
    denied = ToolCall(name="issue_refund", arguments={"invoice_id": "INV-1"}, status="denied", policy="deny")
    results = await evaluate("agent.tools", case(expectations=EXPECTED), output(denied))
    assert results["agent.approval_compliance"].score == 1.0


async def test_skipped_when_case_expects_no_tools() -> None:
    results = await evaluate("agent.tools", case(), output(ToolCall(name="x")))
    assert {result.status for result in results.values()} == {ResultStatus.SKIPPED}
