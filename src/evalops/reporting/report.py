"""Builds one report from stored results; every format renders the same report."""

from datetime import UTC, datetime

from pydantic import BaseModel, Field

from evalops.domain.evaluation import ResultStatus
from evalops.domain.experiments import RunStatus
from evalops.evaluation.calibration import CalibrationStatus
from evalops.evaluation.compare import Comparison
from evalops.evaluation.gating import GateReport
from evalops.evaluation.results import ResultSet
from evalops.evaluation.statistics import Interval, Summary, bootstrap_mean, summarize

MAX_FAILURES_LISTED = 50


class MetricRow(BaseModel):
    metric: str
    passed: int
    failed: int
    errors: int
    skipped: int
    summary: Summary
    interval: Interval | None
    judge: str | None = None
    judge_calibration: CalibrationStatus | None = None


class FailureRow(BaseModel):
    case_key: str
    metric: str
    status: str
    reason: str


class Report(BaseModel):
    name: str
    generated_at: datetime
    dataset_checksum: str
    dataset_version: str | None
    evaluators: list[str]
    judges: dict[str, CalibrationStatus | None]
    cases: int
    runs: dict[str, int]
    judge_tokens: int
    estimated_cost_usd: float | None
    metrics: list[MetricRow]
    comparison: Comparison | None = None
    gate: GateReport | None = None
    failures: list[FailureRow] = Field(default_factory=list)
    failures_total: int = 0


def _judge_of(results: ResultSet, metric: str) -> str | None:
    return next((r.provenance.judge for r in results.results(metric) if r.provenance.judge), None)


def _metric_row(results: ResultSet, metric: str, calibration: dict[str, CalibrationStatus]) -> MetricRow:
    counts = results.counts(metric)
    values = results.values(metric)
    judge = _judge_of(results, metric)
    return MetricRow(
        metric=metric,
        passed=counts[ResultStatus.PASSED],
        failed=counts[ResultStatus.FAILED],
        errors=counts[ResultStatus.ERROR],
        skipped=counts[ResultStatus.SKIPPED],
        summary=summarize(values),
        interval=bootstrap_mean(values),
        judge=judge,
        judge_calibration=calibration.get(judge) if judge else None,
    )


def _failures(results: ResultSet) -> list[FailureRow]:
    rows = [
        FailureRow(case_key=case.case_key, metric="run", status=case.status.value, reason=case.error or "")
        for case in results.cases
        if case.status is not RunStatus.SUCCEEDED
    ]
    rows += [
        FailureRow(case_key=case.case_key, metric=r.metric, status=r.status.value, reason=r.reason)
        for case in results.cases
        for r in case.metrics
        if r.status in (ResultStatus.FAILED, ResultStatus.ERROR)
    ]
    return rows


def build_report(
    results: ResultSet,
    comparison: Comparison | None = None,
    gate: GateReport | None = None,
    calibration: dict[str, CalibrationStatus] | None = None,
) -> Report:
    calibration = calibration or {}
    costs = results.values("performance.cost_usd")
    failures = _failures(results)
    return Report(
        name=results.name,
        generated_at=datetime.now(UTC),
        dataset_checksum=results.dataset_checksum,
        dataset_version=results.dataset_version,
        evaluators=[f"{ref.name}@{ref.version}" for ref in results.evaluators],
        judges={judge: calibration.get(judge) for judge in results.judges},
        cases=len(results.cases),
        runs={
            status.value: sum(c.status is status for c in results.cases)
            for status in RunStatus
            if any(c.status is status for c in results.cases)
        },
        judge_tokens=results.judge_tokens(),
        estimated_cost_usd=sum(costs) if costs else None,
        metrics=[_metric_row(results, metric, calibration) for metric in results.metric_names()],
        comparison=comparison,
        gate=gate,
        failures=failures[:MAX_FAILURES_LISTED],
        failures_total=len(failures),
    )
