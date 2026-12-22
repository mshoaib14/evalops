"""One error shape for every failure. Stack traces and secrets never leave the process."""

import logging

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from evalops.core.errors import ErrorCategory, EvalOpsError
from evalops.core.redaction import redact

logger = logging.getLogger(__name__)


def error_body(category: str, message: str, details: dict[str, object] | None = None) -> dict[str, object]:
    return {"error": {"category": category, "message": message, "details": redact(details or {})}}


async def _known(_: Request, exc: Exception) -> JSONResponse:
    if not isinstance(exc, EvalOpsError):
        raise exc
    return JSONResponse(error_body(exc.category.value, exc.message, exc.details), status_code=exc.status_code)


async def _invalid_request(_: Request, exc: Exception) -> JSONResponse:
    if not isinstance(exc, RequestValidationError):
        raise exc
    errors = [{"location": list(error["loc"]), "message": error["msg"]} for error in exc.errors()]
    return JSONResponse(error_body(ErrorCategory.VALIDATION.value, "request is invalid", {"errors": errors}), 422)


async def _unexpected(_: Request, exc: Exception) -> JSONResponse:
    logger.exception("unhandled error", exc_info=exc)
    return JSONResponse(error_body(ErrorCategory.INTERNAL.value, "internal error"), status_code=500)


def install_error_handlers(app: FastAPI) -> None:
    app.add_exception_handler(EvalOpsError, _known)
    app.add_exception_handler(RequestValidationError, _invalid_request)
    app.add_exception_handler(Exception, _unexpected)
