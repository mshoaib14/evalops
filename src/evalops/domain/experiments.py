"""Experiment and run states. Every move not listed is refused."""

from enum import StrEnum

from evalops.core.state_machine import TransitionTable


class ExperimentStatus(StrEnum):
    CREATED = "CREATED"
    QUEUED = "QUEUED"
    RUNNING = "RUNNING"
    CANCELLING = "CANCELLING"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"
    CANCELLED = "CANCELLED"


class RunStatus(StrEnum):
    PENDING = "PENDING"
    CLAIMED = "CLAIMED"
    EXECUTING = "EXECUTING"
    EVALUATING = "EVALUATING"
    SUCCEEDED = "SUCCEEDED"
    FAILED = "FAILED"
    UNKNOWN_OUTCOME = "UNKNOWN_OUTCOME"
    CANCELLED = "CANCELLED"


class SideEffects(StrEnum):
    """What calling the application may do outside. Decides whether an interrupted case is re-run."""

    NONE = "none"
    IDEMPOTENT = "idempotent"
    UNSAFE = "unsafe"

    @property
    def retry_safe(self) -> bool:
        return self is not SideEffects.UNSAFE


_X = ExperimentStatus
EXPERIMENT_TRANSITIONS = TransitionTable(
    "experiment",
    {
        _X.CREATED: frozenset({_X.QUEUED, _X.FAILED}),
        _X.QUEUED: frozenset({_X.RUNNING, _X.CANCELLED, _X.CANCELLING, _X.COMPLETED}),
        _X.RUNNING: frozenset({_X.COMPLETED, _X.CANCELLING, _X.FAILED}),
        _X.CANCELLING: frozenset({_X.CANCELLED}),
    },
)

_R = RunStatus
RUN_TRANSITIONS = TransitionTable(
    "run",
    {
        _R.PENDING: frozenset({_R.CLAIMED, _R.CANCELLED}),
        _R.CLAIMED: frozenset({_R.EXECUTING, _R.PENDING, _R.CANCELLED}),
        _R.EXECUTING: frozenset({_R.EVALUATING, _R.FAILED, _R.PENDING, _R.UNKNOWN_OUTCOME}),
        _R.EVALUATING: frozenset({_R.SUCCEEDED, _R.EVALUATING}),
    },
)

TERMINAL_RUN_STATUSES = frozenset(status for status in RunStatus if RUN_TRANSITIONS.is_terminal(status))
ACTIVE_RUN_STATUSES = frozenset({_R.CLAIMED, _R.EXECUTING, _R.EVALUATING})
