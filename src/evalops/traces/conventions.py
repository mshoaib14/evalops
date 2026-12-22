"""Attribute names read from OpenTelemetry spans.

Two conventions are common for model applications: the OpenTelemetry GenAI
semantic conventions and OpenInference. Each field lists the names to try, in order.
"""

from evalops.domain.traces import SpanKind

MODEL = ("gen_ai.response.model", "gen_ai.request.model", "llm.model_name")
INPUT_TOKENS = ("gen_ai.usage.input_tokens", "llm.token_count.prompt")
OUTPUT_TOKENS = ("gen_ai.usage.output_tokens", "llm.token_count.completion")
TOOL_NAME = ("gen_ai.tool.name", "tool.name", "mcp.tool.name")
TOOL_SERVER = ("mcp.server.name", "server.address")
TOOL_ARGUMENTS = ("gen_ai.tool.call.arguments", "tool.parameters", "input.value")
TOOL_RESULT = ("gen_ai.tool.call.result", "output.value")
OUTPUT_VALUE = ("output.value", "gen_ai.output.text")
CORRELATION_ID = ("evalops.correlation_id", "correlation_id", "mcp.correlation_id")
APPROVED = ("evalops.tool.approved", "mcp.approval.granted")
RETRIEVAL_DOCUMENT_PREFIX = "retrieval.documents."

# gen_ai.operation.name values and OpenInference span kinds, mapped to canonical kinds.
OPERATION_KINDS: dict[str, SpanKind] = {
    "chat": SpanKind.LLM,
    "text_completion": SpanKind.LLM,
    "generate_content": SpanKind.LLM,
    "execute_tool": SpanKind.TOOL,
    "invoke_agent": SpanKind.AGENT,
    "create_agent": SpanKind.AGENT,
    "llm": SpanKind.LLM,
    "tool": SpanKind.TOOL,
    "agent": SpanKind.AGENT,
    "retriever": SpanKind.RETRIEVAL,
}
KIND_ATTRIBUTES = ("gen_ai.operation.name", "openinference.span.kind")
OTLP_ERROR_STATUS = 2
