import pytest

from evalops.application.catalog import IntegrationInput
from evalops.core.errors import InvalidStateTransitionError
from evalops.domain.datasets import dataset_checksum
from evalops.domain.experiments import (
    EXPERIMENT_TRANSITIONS,
    RUN_TRANSITIONS,
    ExperimentStatus,
    RunStatus,
    SideEffects,
)
from evalops.evaluation.compare import Direction, compare
from tests.helpers import case, result_set, uniform


def test_dataset_checksum_ignores_order_but_not_content() -> None:
    first, second = case("a"), case("b")
    assert dataset_checksum([first, second]) == dataset_checksum([second, first])
    changed = case("b", reference={"answer": "different"})
    assert dataset_checksum([first, second]) != dataset_checksum([first, changed])


def test_run_states_only_move_forward() -> None:
    assert RUN_TRANSITIONS.allows(RunStatus.EXECUTING, RunStatus.UNKNOWN_OUTCOME)
    with pytest.raises(InvalidStateTransitionError):
        RUN_TRANSITIONS.check(RunStatus.SUCCEEDED, RunStatus.PENDING)
    with pytest.raises(InvalidStateTransitionError):
        RUN_TRANSITIONS.check(RunStatus.UNKNOWN_OUTCOME, RunStatus.PENDING)
    assert RUN_TRANSITIONS.is_terminal(RunStatus.UNKNOWN_OUTCOME)
    assert not EXPERIMENT_TRANSITIONS.allows(ExperimentStatus.COMPLETED, ExperimentStatus.RUNNING)


def test_compare_reports_direction_and_case_changes() -> None:
    baseline = result_set(uniform("rag.recall_at_k", [0.0] * 30 + [1.0] * 10))
    current = result_set(uniform("rag.recall_at_k", [1.0] * 39 + [0.0]))
    comparison = compare(current, baseline)
    delta = next(item for item in comparison.metrics if item.metric == "rag.recall_at_k")
    assert delta.direction is Direction.IMPROVED
    assert delta.paired_cases == 40
    assert len(comparison.fixes) == 30
    assert [change.case_key for change in comparison.regressions] == ["case-039"]


def test_lower_is_better_for_latency() -> None:
    baseline = result_set(uniform("performance.latency_ms", [100.0] * 30))
    current = result_set(uniform("performance.latency_ms", [200.0] * 30))
    delta = compare(current, baseline).metrics[0]
    assert delta.direction is Direction.REGRESSED


def test_a_server_integration_is_unsafe_unless_declared_otherwise() -> None:
    integration = IntegrationInput(name="app", kind="python", config={"target": "app:answer"})
    assert integration.side_effects is SideEffects.UNSAFE
