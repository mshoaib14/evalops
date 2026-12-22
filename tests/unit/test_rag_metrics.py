import math

import pytest

from evalops.domain.evaluation import ApplicationOutput, ResultStatus
from evalops.domain.traces import RetrievedItem
from evalops.evaluation.metrics.rag import ndcg_at_k, precision_at_k, reciprocal_rank
from tests.helpers import case, evaluate


def retrieved(*ids: str, text: str = "") -> list[RetrievedItem]:
    return [RetrievedItem(document_id=identifier, text=text) for identifier in ids]


def test_known_values_for_one_ranking() -> None:
    ranked, relevant = ["a", "x", "b", "y"], {"a", "b"}
    assert precision_at_k(ranked, relevant, 4) == 0.5
    assert reciprocal_rank(["x", "a"], relevant, 2) == 0.5
    expected = (1 + 1 / math.log2(4)) / (1 + 1 / math.log2(3))
    assert ndcg_at_k(ranked, relevant, 4) == pytest.approx(expected)


async def test_retrieval_metrics_on_a_case() -> None:
    subject = case(expectations={"relevant_document_ids": ["a", "b"]})
    output = ApplicationOutput(retrieved=retrieved("x", "a", "y"))
    results = await evaluate("rag.retrieval", subject, output, {"k": 3})
    assert results["rag.recall_at_k"].score == 0.5
    assert results["rag.hit_rate_at_k"].score == 1.0
    assert results["rag.mrr"].score == 0.5
    assert results["rag.recall_at_k"].status is ResultStatus.FAILED


async def test_precision_passes_at_the_best_reachable_value() -> None:
    # One relevant document and k=3: 1/3 is the best any ranking can do.
    subject = case(expectations={"relevant_document_ids": ["a"]})
    results = await evaluate("rag.retrieval", subject, ApplicationOutput(retrieved=retrieved("a", "x", "y")), {"k": 3})
    precision = results["rag.precision_at_k"]
    assert precision.score == pytest.approx(1 / 3, abs=1e-6)
    assert precision.status is ResultStatus.PASSED
    missed = await evaluate("rag.retrieval", subject, ApplicationOutput(retrieved=retrieved("x", "y", "z")), {"k": 3})
    assert missed["rag.precision_at_k"].status is ResultStatus.FAILED


async def test_retrieval_is_skipped_without_relevant_documents() -> None:
    results = await evaluate("rag.retrieval", case(), ApplicationOutput(retrieved=retrieved("a")))
    assert {result.status for result in results.values()} == {ResultStatus.SKIPPED}


async def test_invented_citation_is_not_grounded() -> None:
    subject = case(expectations={"citations": ["a"]})
    output = ApplicationOutput(answer="see [b]", citations=["a", "b"], retrieved=retrieved("a"))
    results = await evaluate("rag.citations", subject, output)
    assert results["rag.citation_grounded"].score == 0.5
    assert [item.reference for item in results["rag.citation_grounded"].evidence] == ["b"]
    assert results["rag.citation_recall"].score == 1.0


async def test_evidence_coverage_reads_retrieved_text() -> None:
    subject = case(
        reference={"evidence_spans": ["kept for 30 days", "never deleted"]}, expectations={"citations": ["a"]}
    )
    output = ApplicationOutput(citations=["a"], retrieved=retrieved("a", text="Snapshots are kept for 30 days."))
    results = await evaluate("rag.citations", subject, output)
    assert results["rag.evidence_coverage"].score == 0.5
