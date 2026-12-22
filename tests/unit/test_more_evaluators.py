import json
from types import SimpleNamespace
from typing import Any

import httpx
import pytest

from evalops.adapters.retrievers import RetrieverApplication
from evalops.adapters.traced import HubTracedApplication
from evalops.domain.evaluation import ApplicationOutput, ResultStatus
from evalops.domain.experiments import SideEffects
from evalops.evaluation.engine.base import EvaluationContext
from evalops.evaluation.engine.registry import build, catalog
from evalops.evaluation.engine.runner import run_evaluator
from evalops.evaluation.judges.config import JudgeConfig
from evalops.evaluation.judges.judge import Judge
from evalops.integrations import frameworks
from evalops.reporting.render import to_csv, to_html
from evalops.reporting.report import build_report
from evalops.traces.hub import HubTraceSource
from tests.helpers import case, evaluate, result_set, uniform
from tests.unit.test_judges import PASS, Scripted

JUDGE = JudgeConfig(name="grader", version="1.0.0", provider="recorded", model="m", max_output_tokens=256)


def test_the_catalog_lists_every_builtin() -> None:
    names = {evaluator.name for evaluator in catalog()}
    assert {"rag.retrieval", "agent.tools", "security.checks", "model.correctness", "performance.usage"} <= names
    assert len(names) == 19


async def test_exact_match_assertions_and_structured_output() -> None:
    subject = case(
        reference={"answer": "30 days."},
        expectations={"assertions": [{"kind": "contains", "value": "30"}, {"kind": "max_length", "value": 3}]},
    )
    results = await evaluate("general.exact_match", subject, ApplicationOutput(answer="30 Days"))
    assert results["general.exact_match"].score == 1.0
    asserted = await evaluate("general.assertions", subject, ApplicationOutput(answer="30 days"))
    assert asserted["general.assertions"].score == 0.5
    schema = {"type": "object", "required": ["days"], "properties": {"days": {"type": "integer"}}}
    shaped = case(expectations={"output_schema": schema})
    assert (await evaluate("general.structured_output", shaped, ApplicationOutput(answer='{"days": 30}')))[
        "general.structured_output"
    ].score == 1.0
    assert (await evaluate("general.structured_output", shaped, ApplicationOutput(answer='{"days": "30"}')))[
        "general.structured_output"
    ].score == 0.0
    assert (await evaluate("general.structured_output", shaped, ApplicationOutput(answer="thirty")))[
        "general.structured_output"
    ].score == 0.0


async def test_performance_uses_the_price_table() -> None:
    evaluator = build("performance.usage", None, {"max_latency_ms": 100})
    output = ApplicationOutput(latency_ms=250, input_tokens=1000, output_tokens=500, model="m")
    results = {
        r.metric: r
        for r in await run_evaluator(evaluator, case(), output, EvaluationContext(prices={"m": (4.0, 20.0)}))
    }
    assert results["performance.latency_ms"].status is ResultStatus.FAILED
    assert results["performance.total_tokens"].value == 1500
    assert results["performance.cost_usd"].value == pytest.approx(0.014)
    unpriced = {r.metric: r for r in await run_evaluator(evaluator, case(), output, EvaluationContext())}
    assert unpriced["performance.cost_usd"].status is ResultStatus.SKIPPED


async def test_rubric_evaluator_records_judge_provenance() -> None:
    evaluator = build("model.correctness", None, None)
    subject = case(reference={"answer": "30 days"})
    context = EvaluationContext(judge=Judge(JUDGE, Scripted(PASS)))
    [result] = await run_evaluator(evaluator, subject, ApplicationOutput(answer="30 days"), context)
    assert result.status is ResultStatus.PASSED
    assert result.provenance.judge == "grader@1.0.0"
    assert result.judge_tokens == 15
    [missing] = await run_evaluator(evaluator, subject, ApplicationOutput(answer="x"), EvaluationContext())
    assert missing.status is ResultStatus.ERROR


class FixedEmbedder:
    model = "embed-1"

    async def embed(self, texts: list[str]) -> list[list[float]]:
        return [[1.0, 0.0], [1.0, 0.0]]


async def test_semantic_similarity_reads_the_embedder() -> None:
    evaluator = build("model.semantic_similarity", None, {"pass_threshold": 0.9})
    context = EvaluationContext(embedder=FixedEmbedder())
    [result] = await run_evaluator(evaluator, case(reference={"answer": "a"}), ApplicationOutput(answer="b"), context)
    assert result.score == pytest.approx(1.0)
    assert result.provenance.model == "embed-1"


async def test_framework_wrappers(monkeypatch: pytest.MonkeyPatch) -> None:
    modules = {
        "ragas.dataset_schema": SimpleNamespace(SingleTurnSample=lambda **fields: fields),
        "deepeval.test_case": SimpleNamespace(LLMTestCase=lambda **fields: fields),
    }
    monkeypatch.setattr(frameworks, "import_quietly", modules.__getitem__)

    class Faithfulness:
        name = "faithfulness"

        async def single_turn_ascore(self, sample: dict[str, Any]) -> float:
            return 0.8 if sample["response"] else 0.0

    class Relevancy:
        score, reason, success = None, None, None

        async def a_measure(self, test_case: dict[str, Any]) -> None:
            self.score, self.reason, self.success = 0.3, "off topic", False

    subject, output = case(reference={"answer": "a"}), ApplicationOutput(answer="a")
    [ragas] = await frameworks.RagasMetric(Faithfulness()).evaluate(subject, output, EvaluationContext())
    assert (ragas.metric, ragas.score, ragas.status) == ("ragas.faithfulness", 0.8, ResultStatus.PASSED)
    [deepeval] = await frameworks.DeepEvalMetric(Relevancy()).evaluate(subject, output, EvaluationContext())
    assert deepeval.status is ResultStatus.FAILED
    assert deepeval.reason == "off topic"


async def test_retrievers_are_read_by_shape() -> None:
    langchain = SimpleNamespace(page_content="kept 30 days", metadata={"source": "retention"})
    llamaindex = SimpleNamespace(score=0.4, node=SimpleNamespace(node_id="n1", metadata={}, get_content=lambda: "text"))

    class Retriever:
        async def ainvoke(self, query: str) -> list[Any]:
            return [langchain, llamaindex, {"document_id": "d"}]

    output = await RetrieverApplication(Retriever(), generate=lambda q, items: f"{len(items)} found").invoke(
        case(), "eo-1"
    )
    assert [item.document_id for item in output.retrieved] == ["retention", "n1", "d"]
    assert output.answer == "3 found"


async def test_hub_trace_source_matches_the_correlation_id() -> None:
    tool, server = "11111111-1111-1111-1111-111111111111", "22222222-2222-2222-2222-222222222222"
    row = {
        "id": "33333333-3333-3333-3333-333333333333",
        "server_id": server,
        "tool_id": tool,
        "correlation_id": "eo-1",
        "operation_type": "read",
        "execution_status": "SUCCEEDED",
        "input_redacted": {},
        "started_at": "2026-12-01T00:00:00Z",
        "policy_decision": {"effect": "allow"},
    }

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.headers["authorization"] == "Bearer reader"
        if request.url.path.endswith("/executions"):
            return httpx.Response(200, json=[row, {**row, "correlation_id": "eo-2"}])
        if "/tools/" in request.url.path:
            return httpx.Response(200, json={"name": "find_customer"})
        return httpx.Response(200, json={"slug": "billing"})

    source = HubTraceSource(
        httpx.AsyncClient(transport=httpx.MockTransport(handler)), "https://hub.example.com", "reader"
    )

    class Inner:
        side_effects = SideEffects.NONE

        async def invoke(self, *_: Any) -> ApplicationOutput:
            return ApplicationOutput(answer="ok")

    output = await HubTracedApplication(Inner(), source).invoke(case(), "eo-1")
    [call] = output.tool_calls()
    assert (call.name, call.server) == ("find_customer", "billing")


def test_html_report_escapes_case_text_and_csv_has_a_row_per_metric() -> None:
    results = result_set(uniform("rag.recall_at_k", [0.0, 1.0]))
    results.cases[0].metrics[0].reason = "<script>alert(1)</script>"
    html = to_html(build_report(results))
    assert "<script>alert(1)</script>" not in html
    rows = to_csv(results).strip().splitlines()
    assert len(rows) == 3
    assert json.dumps("rag.recall_at_k")[1:-1] in rows[1]
