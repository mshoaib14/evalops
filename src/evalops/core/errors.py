"""Errors with a category and an HTTP status. Messages are safe to show to the caller."""

from enum import StrEnum
from typing import Any, ClassVar


class ErrorCategory(StrEnum):
    VALIDATION = "validation"
    AUTHENTICATION = "authentication"
    AUTHORIZATION = "authorization"
    NOT_FOUND = "not_found"
    CONFLICT = "conflict"
    UNSAFE_TARGET = "unsafe_target"
    APPLICATION = "application"
    EVALUATOR = "evaluator"
    JUDGE = "judge"
    TIMEOUT = "timeout"
    BUDGET = "budget"
    INCOMPATIBLE = "incompatible"
    UNAVAILABLE = "unavailable"
    INTERNAL = "internal"


class EvalOpsError(Exception):
    category: ClassVar[ErrorCategory] = ErrorCategory.INTERNAL
    status_code: ClassVar[int] = 500

    def __init__(self, message: str, *, details: dict[str, Any] | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.details = details or {}


class InvalidInputError(EvalOpsError):
    category = ErrorCategory.VALIDATION
    status_code = 422


class AuthenticationError(EvalOpsError):
    category = ErrorCategory.AUTHENTICATION
    status_code = 401


class AccessDeniedError(EvalOpsError):
    category = ErrorCategory.AUTHORIZATION
    status_code = 403


class NotFoundError(EvalOpsError):
    category = ErrorCategory.NOT_FOUND
    status_code = 404


class ConflictError(EvalOpsError):
    category = ErrorCategory.CONFLICT
    status_code = 409


class UnsafeTargetError(EvalOpsError):
    category = ErrorCategory.UNSAFE_TARGET
    status_code = 422


class ApplicationCallError(EvalOpsError):
    category = ErrorCategory.APPLICATION
    status_code = 502


class CallTimeoutError(EvalOpsError):
    category = ErrorCategory.TIMEOUT
    status_code = 504


class JudgeError(EvalOpsError):
    category = ErrorCategory.JUDGE
    status_code = 502


class BudgetExceededError(EvalOpsError):
    category = ErrorCategory.BUDGET
    status_code = 409


class IncompatibleComparisonError(EvalOpsError):
    category = ErrorCategory.INCOMPATIBLE
    status_code = 409


class DependencyUnavailableError(EvalOpsError):
    category = ErrorCategory.UNAVAILABLE
    status_code = 503


class InvalidStateTransitionError(EvalOpsError):
    category = ErrorCategory.CONFLICT
    status_code = 409
