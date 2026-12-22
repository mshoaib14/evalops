"""Correlation ids and the request size limit."""

import re
import uuid
from collections.abc import Awaitable, Callable

from fastapi import Request, Response
from fastapi.responses import JSONResponse

from evalops.api.errors import error_body
from evalops.core.constants import LIMITS
from evalops.core.logging import correlation_id_var

CORRELATION_HEADER = "X-Correlation-ID"
_VALID_CORRELATION_ID = re.compile(r"^[A-Za-z0-9._-]{8,64}$")

Handler = Callable[[Request], Awaitable[Response]]


async def correlation_id_middleware(request: Request, call_next: Handler) -> Response:
    incoming = request.headers.get(CORRELATION_HEADER, "")
    correlation_id = incoming if _VALID_CORRELATION_ID.match(incoming) else uuid.uuid4().hex
    token = correlation_id_var.set(correlation_id)
    try:
        response = await call_next(request)
    finally:
        correlation_id_var.reset(token)
    response.headers[CORRELATION_HEADER] = correlation_id
    return response


async def size_limit_middleware(request: Request, call_next: Handler) -> Response:
    """The limit is checked on the declared length, so a body must declare one: chunked uploads are refused."""
    declared = request.headers.get("content-length")
    if declared is None and "transfer-encoding" in request.headers:
        return JSONResponse(error_body("validation", "send the body with a Content-Length"), status_code=411)
    if declared and declared.isdigit() and int(declared) > LIMITS.max_request_bytes:
        body = error_body("validation", f"request body is larger than {LIMITS.max_request_bytes} bytes")
        return JSONResponse(body, status_code=413)
    return await call_next(request)
