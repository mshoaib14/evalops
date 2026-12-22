"""The portable result of one experiment. Local runs and the server both produce it; comparison,
gates and reports read only this."""

import hashlib
import json
from typing import Any

from pydantic import BaseModel, Field

from evalops.domain.evaluation import ApplicationOutput, MetricResult, ResultStatus
from evalops.domain.experiments import RunStatus

FAILED_RUN_STATUSES = frozenset({RunStatus.FAILED, RunStatus.UNKNOWN_OUTCOME})


class EvaluatorRef(BaseModel):
    name: str
    version: str
    config: dict[str, Any] = Field(default_factory=dict)


class CaseResult(BaseModel):
    case_key: str
    status: RunStatus
    metrics: list[MetricResult] = Field(default_factory=list)
    output: ApplicationOutput | None = None
    error: str | None = None
    labels: list[str] = Field(default_factory=list)

    def metric(self, name: str) -> MetricResult | None:
        return next((result for result in self.metrics if result.metric == name), None)


class ResultSet(BaseModel):
    name: str
    dataset_checksum: str
    dataset_version: str | None = None
    evaluators: list[EvaluatorRef]
    judges: list[str] = Field(default_factory=list, description="Judge keys (name@version) used.")
    application: dict[str, Any] = Field(default_factory=dict)
    cases: list[CaseResult]

    @property
    def suite_fingerprint(self) -> str:
        refs = sorted((ref.name, ref.version, json.dumps(ref.config, sort_keys=True)) for ref in self.evaluators)
        return hashlib.sha256(json.dumps([refs, sorted(self.judges)]).encode()).hexdigest()

    def metric_names(self) -> list[str]:
        return sorted({result.metric for case in self.cases for result in case.metrics})

    def results(self, metric: str) -> list[MetricResult]:
        return [result for case in self.cases if (result := case.metric(metric)) is not None]

    def values(self, metric: str) -> list[float]:
        return [number for result in self.results(metric) if result.measured and (number := result.number) is not None]

    def by_case(self, metric: str) -> dict[str, float]:
        values: dict[str, float] = {}
        for case in self.cases:
            result = case.metric(metric)
            if result is not None and result.measured and result.number is not None:
                values[case.case_key] = result.number
        return values

    def failed_runs(self) -> int:
        return sum(case.status in FAILED_RUN_STATUSES for case in self.cases)

    def judge_tokens(self) -> int:
        return sum(result.judge_tokens or 0 for case in self.cases for result in case.metrics)

    def counts(self, metric: str) -> dict[ResultStatus, int]:
        counts = dict.fromkeys(ResultStatus, 0)
        for result in self.results(metric):
            counts[result.status] += 1
        return counts
