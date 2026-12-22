"""Wraps an application so its output also carries the tool calls the MCP hub saw for the same case."""

from evalops.adapters.application import Application
from evalops.domain.datasets import EvaluationCase
from evalops.domain.evaluation import ApplicationOutput
from evalops.domain.traces import Trace
from evalops.traces.hub import HubTraceSource


def merge_traces(own: Trace | None, hub: Trace) -> Trace:
    if own is None:
        return hub
    known = {span.span_id for span in own.spans}
    return own.model_copy(update={"spans": [*own.spans, *(s for s in hub.spans if s.span_id not in known)]})


class HubTracedApplication:
    def __init__(self, inner: Application, hub: HubTraceSource) -> None:
        self.side_effects = inner.side_effects
        self._inner = inner
        self._hub = hub

    async def invoke(self, case: EvaluationCase, correlation_id: str) -> ApplicationOutput:
        output = await self._inner.invoke(case, correlation_id)
        hub_trace = await self._hub.trace(correlation_id)
        return output.model_copy(update={"trace": merge_traces(output.trace, hub_trace)})
