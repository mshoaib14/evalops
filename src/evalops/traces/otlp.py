"""Maps OTLP trace exports (JSON or protobuf) to canonical traces. Unknown attributes are kept, redacted."""

import base64
import json
import re
from collections import defaultdict
from datetime import UTC, datetime
from typing import Any

from google.protobuf.json_format import MessageToDict
from opentelemetry.proto.collector.trace.v1.trace_service_pb2 import ExportTraceServiceRequest

from evalops.core.constants import LIMITS
from evalops.core.errors import InvalidInputError
from evalops.core.redaction import redact
from evalops.domain.traces import RetrievedItem, Span, SpanKind, ToolCall, Trace
from evalops.traces import conventions as names

_DOCUMENT_KEY = re.compile(r"^retrieval\.documents\.(\d+)\.document\.(id|content|score)$")
_ID_FIELDS = ("traceId", "spanId", "parentSpanId")


def _value(raw: dict[str, Any]) -> Any:
    if "arrayValue" in raw:
        return [_value(item) for item in raw["arrayValue"].get("values", [])]
    if "kvlistValue" in raw:
        return {item["key"]: _value(item["value"]) for item in raw["kvlistValue"].get("values", [])}
    for key in ("stringValue", "boolValue", "doubleValue"):
        if key in raw:
            return raw[key]
    if "intValue" in raw:
        return int(raw["intValue"])
    return None


def attributes(raw: list[dict[str, Any]] | None) -> dict[str, Any]:
    return {item["key"]: _value(item.get("value", {})) for item in raw or []}


def _first(attrs: dict[str, Any], keys: tuple[str, ...]) -> Any:
    return next((attrs[key] for key in keys if attrs.get(key) is not None), None)


def _time(nanos: str | int | None) -> datetime | None:
    if not nanos:
        return None
    return datetime.fromtimestamp(int(nanos) / 1e9, tz=UTC)


def _kind(attrs: dict[str, Any]) -> SpanKind:
    label = _first(attrs, names.KIND_ATTRIBUTES)
    if label is None:
        return SpanKind.TOOL if _first(attrs, names.TOOL_NAME) else SpanKind.OTHER
    return names.OPERATION_KINDS.get(str(label).lower(), SpanKind.OTHER)


def _json_or_text(value: Any) -> Any:
    if isinstance(value, str):
        try:
            return json.loads(value)
        except ValueError:
            return value
    return value


def _documents(attrs: dict[str, Any]) -> list[RetrievedItem]:
    found: dict[int, dict[str, Any]] = defaultdict(dict)
    for key, value in attrs.items():
        match = _DOCUMENT_KEY.match(key)
        if match:
            found[int(match.group(1))][match.group(2)] = value
    return [
        RetrievedItem(document_id=str(doc.get("id")), text=doc.get("content"), score=doc.get("score"))
        for _, doc in sorted(found.items())
        if doc.get("id") is not None
    ]


def _tool(attrs: dict[str, Any], failed: bool) -> ToolCall | None:
    name = _first(attrs, names.TOOL_NAME)
    if name is None:
        return None
    arguments = _json_or_text(_first(attrs, names.TOOL_ARGUMENTS))
    approved = _first(attrs, names.APPROVED)
    return ToolCall(
        name=str(name),
        server=_first(attrs, names.TOOL_SERVER),
        arguments=redact(arguments) if isinstance(arguments, dict) else {},
        output=redact(_json_or_text(_first(attrs, names.TOOL_RESULT))),
        status="failed" if failed else "succeeded",
        approved=None if approved is None else bool(approved),
    )


def map_span(raw: dict[str, Any]) -> Span:
    attrs = attributes(raw.get("attributes"))
    failed = raw.get("status", {}).get("code") in (names.OTLP_ERROR_STATUS, "STATUS_CODE_ERROR")
    kind = _kind(attrs)
    known = {key for key in attrs if key.startswith(("gen_ai.", "llm.", "tool.", names.RETRIEVAL_DOCUMENT_PREFIX))}
    return Span(
        span_id=raw["spanId"],
        parent_id=raw.get("parentSpanId") or None,
        kind=kind,
        name=raw.get("name", ""),
        start_time=_time(raw.get("startTimeUnixNano")),
        end_time=_time(raw.get("endTimeUnixNano")),
        status="error" if failed else "ok",
        error=raw.get("status", {}).get("message") if failed else None,
        model=_first(attrs, names.MODEL),
        input_tokens=_first(attrs, names.INPUT_TOKENS),
        output_tokens=_first(attrs, names.OUTPUT_TOKENS),
        tool=_tool(attrs, failed) if kind in (SpanKind.TOOL, SpanKind.OTHER) else None,
        retrieved=_documents(attrs),
        attributes=redact({key: value for key, value in attrs.items() if key not in known}),
    )


def _final_answer(spans: list[tuple[dict[str, Any], Span]]) -> str | None:
    roots = [(raw, span) for raw, span in spans if span.parent_id is None]
    for raw, _ in roots:
        value = _first(attributes(raw.get("attributes")), names.OUTPUT_VALUE)
        if isinstance(value, str):
            return value
    return None


def map_export(payload: dict[str, Any]) -> list[Trace]:
    """One canonical trace per trace id in an OTLP ``ExportTraceServiceRequest`` (JSON form)."""
    grouped: dict[str, list[tuple[dict[str, Any], Span]]] = defaultdict(list)
    for resource in payload.get("resourceSpans", []):
        for scope in resource.get("scopeSpans", []):
            for raw in scope.get("spans", []):
                grouped[raw["traceId"]].append((raw, map_span(raw)))
    traces = []
    for trace_id, spans in grouped.items():
        if len(spans) > LIMITS.max_spans_per_trace:
            raise InvalidInputError(f"trace {trace_id} has {len(spans)} spans, above {LIMITS.max_spans_per_trace}")
        correlation = next(
            (value for raw, _ in spans if (value := _first(attributes(raw.get("attributes")), names.CORRELATION_ID))),
            None,
        )
        traces.append(
            Trace(
                trace_id=trace_id,
                correlation_id=correlation,
                final_answer=_final_answer(spans),
                spans=[span for _, span in spans],
            )
        )
    return traces


def _hex_ids(node: Any) -> Any:
    """Protobuf JSON encodes ids as base64; OTLP/JSON uses hex. Convert so both paths agree."""
    if isinstance(node, dict):
        return {
            key: base64.b64decode(value).hex() if key in _ID_FIELDS and value else _hex_ids(value)
            for key, value in node.items()
        }
    if isinstance(node, list):
        return [_hex_ids(item) for item in node]
    return node


def decode_protobuf(body: bytes) -> dict[str, Any]:
    request = ExportTraceServiceRequest()
    try:
        request.ParseFromString(body)
    except Exception as exc:
        raise InvalidInputError("body is not an OTLP protobuf export") from exc
    converted: dict[str, Any] = _hex_ids(MessageToDict(request))
    return converted
