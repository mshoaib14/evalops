"""Retrieval and citation metrics. They need relevant ids or expected citations on the case."""

import math
from typing import Literal

from pydantic import Field

from evalops.domain.datasets import CaseField, EvaluationCase
from evalops.domain.evaluation import ApplicationOutput, Evidence, MetricResult, ResultStatus
from evalops.domain.traces import RetrievedItem
from evalops.evaluation.engine.base import EvaluationContext, Evaluator, EvaluatorConfig
from evalops.evaluation.engine.registry import register
from evalops.evaluation.metrics._text import contains


def _ranked_ids(items: list[RetrievedItem], level: str) -> list[str]:
    seen: list[str] = []
    for item in items:
        identifier = item.chunk_id if level == "chunk" else item.document_id
        if identifier and identifier not in seen:
            seen.append(identifier)
    return seen


def precision_at_k(ranked: list[str], relevant: set[str], k: int) -> float:
    return len(set(ranked[:k]) & relevant) / k


def ideal_precision(relevant: set[str], k: int) -> float:
    """The best precision@k any ranking can reach when fewer than k ids are relevant."""
    return min(len(relevant), k) / k


def recall_at_k(ranked: list[str], relevant: set[str], k: int) -> float:
    return len(set(ranked[:k]) & relevant) / len(relevant)


def hit_rate_at_k(ranked: list[str], relevant: set[str], k: int) -> float:
    return 1.0 if set(ranked[:k]) & relevant else 0.0


def reciprocal_rank(ranked: list[str], relevant: set[str], k: int) -> float:
    for position, identifier in enumerate(ranked[:k], start=1):
        if identifier in relevant:
            return 1 / position
    return 0.0


def ndcg_at_k(ranked: list[str], relevant: set[str], k: int) -> float:
    """Binary relevance NDCG."""
    gains = sum(1 / math.log2(position + 1) for position, item in enumerate(ranked[:k], 1) if item in relevant)
    ideal = sum(1 / math.log2(position + 1) for position in range(1, min(len(relevant), k) + 1))
    return gains / ideal


RETRIEVAL_METRICS = {
    "precision_at_k": precision_at_k,
    "recall_at_k": recall_at_k,
    "hit_rate_at_k": hit_rate_at_k,
    "mrr": reciprocal_rank,
    "ndcg_at_k": ndcg_at_k,
}


class RetrievalConfig(EvaluatorConfig):
    k: int = Field(default=5, ge=1, le=100)
    level: Literal["document", "chunk"] = "document"


@register
class Retrieval(Evaluator[RetrievalConfig]):
    name = "rag.retrieval"
    version = "1.0.0"
    requires = frozenset({CaseField.RELEVANT_DOCUMENTS})
    metrics = tuple(f"rag.{metric}" for metric in RETRIEVAL_METRICS)
    description = "Precision@k, recall@k, hit rate@k, MRR and NDCG@k of the retrieved ids against the relevant ids."
    config_model = RetrievalConfig

    def _relevant(self, case: EvaluationCase) -> set[str]:
        expected = case.expectations
        ids = expected.relevant_chunk_ids if self.config.level == "chunk" else expected.relevant_document_ids
        return set(ids)

    async def evaluate(
        self, case: EvaluationCase, output: ApplicationOutput, _: EvaluationContext
    ) -> list[MetricResult]:
        relevant = self._relevant(case)
        if not relevant:
            return [self.skipped(metric, f"case has no relevant {self.config.level} ids") for metric in self.metrics]
        ranked = _ranked_ids(output.retrieved_items(), self.config.level)
        k = self.config.k
        found = [Evidence(kind="retrieved", reference=item) for item in ranked[:k] if item in relevant]
        reason = f"{len(found)} of {len(relevant)} relevant in the top {k} ({len(ranked)} retrieved)"
        results = [
            self.scored(f"rag.{metric}", compute(ranked, relevant, k), reason, found)
            for metric, compute in RETRIEVAL_METRICS.items()
        ]
        return [self._precision_status(result, ranked, relevant, k) for result in results]

    def _precision_status(self, result: MetricResult, ranked: list[str], relevant: set[str], k: int) -> MetricResult:
        """Precision passes against the best reachable value, so one relevant id with k=5 can still pass."""
        if result.metric != "rag.precision_at_k" or result.score is None:
            return result
        found = len(set(ranked[:k]) & relevant)
        passed = found / min(len(relevant), k) >= self.config.pass_threshold
        status = ResultStatus.PASSED if passed else ResultStatus.FAILED
        note = f"; best reachable {ideal_precision(relevant, k):.3f}"
        return result.model_copy(update={"status": status, "reason": result.reason + note})


@register
class Citations(Evaluator[EvaluatorConfig]):
    name = "rag.citations"
    version = "1.0.0"
    metrics = ("rag.citation_present", "rag.citation_grounded", "rag.citation_recall", "rag.evidence_coverage")
    description = (
        "Whether the answer cites sources, whether every citation was actually retrieved, how many expected "
        "citations appear, and how much of the expected evidence was retrieved."
    )

    async def evaluate(
        self, case: EvaluationCase, output: ApplicationOutput, _: EvaluationContext
    ) -> list[MetricResult]:
        retrieved = output.retrieved_items()
        return [
            self._present(case, output),
            self._grounded(output, {item.document_id for item in retrieved}),
            self._recall(case, output),
            self._evidence(case, retrieved),
        ]

    def _present(self, case: EvaluationCase, output: ApplicationOutput) -> MetricResult:
        if not (case.expectations.citations or case.expectations.relevant_document_ids):
            return self.skipped("rag.citation_present", "case expects no citations")
        cited = bool(output.citations)
        return self.scored("rag.citation_present", 1.0 if cited else 0.0, "cites sources" if cited else "no citation")

    def _grounded(self, output: ApplicationOutput, retrieved: set[str]) -> MetricResult:
        if not output.citations:
            return self.skipped("rag.citation_grounded", "answer has no citations")
        invented = [citation for citation in output.citations if citation not in retrieved]
        evidence = [Evidence(kind="not_retrieved", reference=citation) for citation in invented]
        score = 1 - len(invented) / len(output.citations)
        return self.scored("rag.citation_grounded", score, f"{len(invented)} citations were not retrieved", evidence)

    def _recall(self, case: EvaluationCase, output: ApplicationOutput) -> MetricResult:
        expected = set(case.expectations.citations)
        if not expected:
            return self.skipped("rag.citation_recall", "case has no expected citations")
        missing = sorted(expected - set(output.citations))
        evidence = [Evidence(kind="missing_citation", reference=citation) for citation in missing]
        score = 1 - len(missing) / len(expected)
        return self.scored("rag.citation_recall", score, f"{len(missing)} expected citations missing", evidence)

    def _evidence(self, case: EvaluationCase, retrieved: list[RetrievedItem]) -> MetricResult:
        spans = case.reference.evidence_spans
        if not spans:
            return self.skipped("rag.evidence_coverage", "case has no evidence spans")
        texts = " ".join(item.text or "" for item in retrieved)
        missing = [span for span in spans if not contains(texts, span)]
        evidence = [Evidence(kind="missing_evidence", reference=span) for span in missing]
        score = 1 - len(missing) / len(spans)
        return self.scored("rag.evidence_coverage", score, f"{len(missing)} evidence spans not retrieved", evidence)
