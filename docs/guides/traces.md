# Traces

Agent and retrieval metrics read a trace: one tree of spans per case, with tool calls, retrieved
items, model calls and timing. A trace reaches EvalOps in one of four ways.

| Source | How |
|---|---|
| Your application's output | Return `trace` in the `ApplicationOutput`, or map it with `response.trace` in an HTTP integration |
| Direct submission | `POST /traces` with the canonical shape below |
| OpenTelemetry | `POST /otlp/v1/traces`, JSON or protobuf, from any OTLP exporter (Langfuse, Phoenix, your own) |
| MCP Integration Hub | An integration with `hub: {base_url, credential}` reads the case's tool executions from the hub |

```json
{
  "trace_id": "case-42",
  "correlation_id": "run-7f3a-case-42",
  "final_answer": "Refund requested; a manager will approve it.",
  "spans": [
    {"span_id": "1", "kind": "tool", "name": "billing.refund",
     "tool": {"name": "billing.refund", "server": "billing", "arguments": {"invoice": "INV-2041"},
              "status": "succeeded", "policy": "require_approval", "approved": true}}
  ]
}
```

## OpenTelemetry mapping

OTLP spans are mapped from the GenAI semantic conventions and OpenInference attributes: model,
token counts, tool name and arguments, retrieved documents. The correlation id is read from
`evalops.correlation_id`, `correlation_id` or `mcp.correlation_id`. At most 2,000 spans per trace.

## The MCP Integration Hub

The worker sends one correlation id per case to your agent, which passes it to the hub as
`X-Correlation-ID`. After the case, EvalOps reads the hub's executions with a read-only token and
maps each to a tool span with its policy decision and approval state.

The hub's execution list filters by status only, so EvalOps reads the latest 200 executions and
matches the correlation id itself. Evaluate a case while its executions are in that window.

Span payloads are redacted before they are stored (keys such as `password` or `token`, and values
that look like credentials).
