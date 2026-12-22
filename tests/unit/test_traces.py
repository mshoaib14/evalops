import json
from datetime import UTC, datetime
from uuid import uuid4

from opentelemetry.proto.collector.trace.v1.trace_service_pb2 import ExportTraceServiceRequest
from opentelemetry.proto.common.v1.common_pb2 import AnyValue, KeyValue
from opentelemetry.proto.trace.v1.trace_pb2 import ResourceSpans, ScopeSpans, Span, Status

from evalops.domain.traces import SpanKind
from evalops.traces.hub import HubExecution, map_execution
from evalops.traces.otlp import decode_protobuf, map_export

TRACE_ID, ROOT, TOOL, RETRIEVE = (
    "0af7651916cd43dd8448eb211c80319c",
    "b7ad6b7169203331",
    "00f067aa0ba902b7",
    "1111111111111111",
)


def kv(key: str, value: object) -> dict[str, object]:
    if isinstance(value, int):
        return {"key": key, "value": {"intValue": str(value)}}
    return {"key": key, "value": {"stringValue": value}}


EXPORT = {
    "resourceSpans": [
        {
            "scopeSpans": [
                {
                    "spans": [
                        {
                            "traceId": TRACE_ID,
                            "spanId": ROOT,
                            "name": "agent",
                            "attributes": [
                                kv("gen_ai.operation.name", "invoke_agent"),
                                kv("output.value", "Refund issued"),
                                kv("evalops.correlation_id", "eo-1"),
                            ],
                        },
                        {
                            "traceId": TRACE_ID,
                            "spanId": TOOL,
                            "parentSpanId": ROOT,
                            "name": "execute_tool issue_refund",
                            "attributes": [
                                kv("gen_ai.operation.name", "execute_tool"),
                                kv("gen_ai.tool.name", "issue_refund"),
                                kv("gen_ai.tool.call.arguments", json.dumps({"invoice": "INV-1", "api_key": "x"})),
                            ],
                            "status": {"code": 2, "message": "timeout"},
                        },
                        {
                            "traceId": TRACE_ID,
                            "spanId": RETRIEVE,
                            "parentSpanId": ROOT,
                            "attributes": [
                                kv("openinference.span.kind", "RETRIEVER"),
                                kv("retrieval.documents.1.document.id", "b"),
                                kv("retrieval.documents.0.document.id", "a"),
                            ],
                        },
                    ]
                }
            ]
        }
    ]
}


def test_otlp_json_maps_to_one_canonical_trace() -> None:
    [trace] = map_export(EXPORT)
    assert trace.correlation_id == "eo-1"
    assert trace.final_answer == "Refund issued"
    [call] = trace.tool_calls()
    assert call.name == "issue_refund"
    assert call.status == "failed"
    assert call.arguments["api_key"] == "[REDACTED]"
    assert [item.document_id for item in trace.retrieved()] == ["a", "b"]


def test_protobuf_and_json_exports_agree() -> None:
    span = Span(
        trace_id=bytes.fromhex(TRACE_ID),
        span_id=bytes.fromhex(TOOL),
        name="execute_tool issue_refund",
        attributes=[KeyValue(key="gen_ai.tool.name", value=AnyValue(string_value="issue_refund"))],
        status=Status(code=Status.STATUS_CODE_ERROR),
    )
    request = ExportTraceServiceRequest(resource_spans=[ResourceSpans(scope_spans=[ScopeSpans(spans=[span])])])
    [trace] = map_export(decode_protobuf(request.SerializeToString()))
    assert trace.trace_id == TRACE_ID
    assert trace.spans[0].span_id == TOOL
    assert trace.tool_calls()[0].status == "failed"


def execution(status: str, effect: str) -> HubExecution:
    return HubExecution(
        id=uuid4(),
        server_id=uuid4(),
        tool_id=uuid4(),
        correlation_id="eo-1",
        operation_type="write",
        execution_status=status,
        input_redacted={"invoice": "INV-1"},
        policy_decision={"effect": effect},
        started_at=datetime(2026, 12, 1, tzinfo=UTC),
    )


def test_hub_approval_and_denial_reach_the_span() -> None:
    approved = map_execution(execution("SUCCEEDED", "require_approval"), "issue_refund", "billing")
    assert approved.kind is SpanKind.TOOL
    assert approved.tool is not None
    assert approved.tool.approved is True
    waiting = map_execution(execution("AWAITING_APPROVAL", "require_approval"), "issue_refund", "billing").tool
    assert waiting is not None
    assert waiting.approved is False
    assert not waiting.executed
    denied = map_execution(execution("FAILED", "deny"), "delete_account", "accounts").tool
    assert denied is not None
    assert denied.status == "denied"
