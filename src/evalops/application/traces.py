"""Stored traces: submitted directly, sent over OTLP, or collected by workers from the MCP hub."""

import uuid
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from evalops.application.context import ServiceContext, get_owned
from evalops.core.errors import ConflictError
from evalops.core.redaction import redact
from evalops.domain.access import Scope
from evalops.domain.traces import Span, Trace
from evalops.infrastructure.database.models import AuditEvent, TraceRow, TraceSpanRow


async def store_trace(
    session: AsyncSession,
    organization_id: uuid.UUID,
    project_id: uuid.UUID,
    trace: Trace,
    source: str,
    run_id: uuid.UUID | None = None,
) -> TraceRow:
    existing = await session.scalar(
        select(TraceRow).where(TraceRow.project_id == project_id, TraceRow.trace_id == trace.trace_id)
    )
    if existing is not None:
        raise ConflictError(f"trace {trace.trace_id} was already stored")
    row = TraceRow(
        organization_id=organization_id,
        project_id=project_id,
        trace_id=trace.trace_id,
        correlation_id=trace.correlation_id,
        run_id=run_id,
        source=source,
        final_answer=trace.final_answer,
    )
    session.add(row)
    await session.flush()
    session.add_all(_span_row(organization_id, row.id, span) for span in trace.spans)
    return row


def _span_row(organization_id: uuid.UUID, trace_pk: uuid.UUID, span: Span) -> TraceSpanRow:
    payload: dict[str, Any] = redact(span.model_dump(mode="json"))
    return TraceSpanRow(
        organization_id=organization_id,
        trace_pk=trace_pk,
        span_id=span.span_id,
        parent_id=span.parent_id,
        kind=span.kind.value,
        name=span.name[:300],
        tool_name=span.tool.name if span.tool else None,
        model=span.model,
        status=span.status,
        start_time=span.start_time,
        end_time=span.end_time,
        payload=payload,
    )


async def ingest(context: ServiceContext, traces: list[Trace], source: str) -> list[TraceRow]:
    context.require(Scope.TRACES_WRITE)
    rows = [await store_trace(context.session, context.organization_id, context.project(), t, source) for t in traces]
    context.session.add(
        AuditEvent(
            organization_id=context.organization_id,
            project_id=context.project(),
            actor=context.actor,
            action="traces.ingested",
            target_type="trace",
            details={"count": len(rows), "source": source},
        )
    )
    return rows


async def load_trace(context: ServiceContext, trace_pk: uuid.UUID) -> Trace:
    row = await get_owned(context, TraceRow, trace_pk, "trace")
    spans = await context.session.scalars(select(TraceSpanRow).where(TraceSpanRow.trace_pk == row.id))
    return Trace(
        trace_id=row.trace_id,
        correlation_id=row.correlation_id,
        final_answer=row.final_answer,
        spans=[Span.model_validate(span.payload) for span in spans],
    )


async def list_traces(context: ServiceContext, correlation_id: str | None, limit: int, offset: int) -> list[TraceRow]:
    query = select(TraceRow).where(TraceRow.project_id == context.project())
    if correlation_id:
        query = query.where(TraceRow.correlation_id == correlation_id)
    query = query.order_by(TraceRow.created_at.desc()).limit(limit).offset(offset)
    return list(await context.session.scalars(query))
