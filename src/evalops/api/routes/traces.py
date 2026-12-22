"""Trace ingestion (canonical JSON and OTLP over HTTP), reading, and the audit log."""

import json
import uuid

from fastapi import APIRouter, Request, status
from pydantic import Field
from sqlalchemy import select

from evalops.api.dependencies import Limit, Offset, ProjectContext
from evalops.api.views import AuditEventView, TraceView, View
from evalops.application import traces
from evalops.core.errors import InvalidInputError
from evalops.domain.access import Scope
from evalops.domain.traces import Trace
from evalops.infrastructure.database.models import AuditEvent
from evalops.traces.otlp import decode_protobuf, map_export

router = APIRouter(prefix="/projects/{project_id}")
PROTOBUF = "application/x-protobuf"


class TraceBatch(View):
    traces: list[Trace] = Field(min_length=1, max_length=500)


class IngestResult(View):
    stored: int


@router.post("/traces", status_code=status.HTTP_201_CREATED)
async def ingest_traces(batch: TraceBatch, context: ProjectContext) -> IngestResult:
    return IngestResult(stored=len(await traces.ingest(context, batch.traces, "direct")))


@router.post(
    "/otlp/v1/traces",
    openapi_extra={"requestBody": {"content": {PROTOBUF: {}, "application/json": {}}}},
)
async def ingest_otlp(request: Request, context: ProjectContext) -> dict[str, object]:
    body = await request.body()
    if request.headers.get("content-type", "").startswith(PROTOBUF):
        payload = decode_protobuf(body)
    else:
        try:
            payload = json.loads(body)
        except ValueError as exc:
            raise InvalidInputError("body is not OTLP JSON") from exc
    await traces.ingest(context, map_export(payload), "otlp")
    # OTLP/HTTP success response: an empty ExportTraceServiceResponse.
    return {}


@router.get("/traces")
async def list_traces(
    context: ProjectContext, correlation_id: str | None = None, limit: Limit = 50, offset: Offset = 0
) -> list[TraceView]:
    return [TraceView.model_validate(row) for row in await traces.list_traces(context, correlation_id, limit, offset)]


@router.get("/traces/{trace_pk}")
async def get_trace(trace_pk: uuid.UUID, context: ProjectContext) -> Trace:
    return await traces.load_trace(context, trace_pk)


@router.get("/audit-events")
async def audit_events(context: ProjectContext, limit: Limit = 100, offset: Offset = 0) -> list[AuditEventView]:
    context.require(Scope.AUDIT_READ)
    query = (
        select(AuditEvent)
        .where(AuditEvent.project_id == context.project())
        .order_by(AuditEvent.created_at.desc())
        .limit(limit)
        .offset(offset)
    )
    return [AuditEventView.model_validate(row) for row in await context.session.scalars(query)]
