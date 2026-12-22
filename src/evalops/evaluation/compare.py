"""Compares an experiment with a baseline over the same cases."""

from enum import StrEnum

from pydantic import BaseModel

from evalops.core.constants import LOWER_IS_BETTER_PREFIXES
from evalops.core.errors import IncompatibleComparisonError
from evalops.domain.evaluation import ResultStatus
from evalops.evaluation.results import ResultSet
from evalops.evaluation.statistics import Interval, Summary, paired_bootstrap_delta, summarize


class Direction(StrEnum):
    IMPROVED = "improved"
    REGRESSED = "regressed"
    UNCHANGED = "unchanged"
    UNCERTAIN = "uncertain"


class MetricDelta(BaseModel):
    metric: str
    current: Summary
    baseline: Summary
    paired_cases: int
    delta: float | None
    interval: Interval | None
    direction: Direction


class CaseChange(BaseModel):
    case_key: str
    metric: str
    before: ResultStatus
    after: ResultStatus


class Comparison(BaseModel):
    metrics: list[MetricDelta]
    regressions: list[CaseChange]
    fixes: list[CaseChange]


def lower_is_better(metric: str) -> bool:
    return metric.startswith(LOWER_IS_BETTER_PREFIXES)


def check_compatible(current: ResultSet, baseline: ResultSet) -> None:
    """Results are comparable only on the same dataset content with the same evaluators and judges."""
    if current.dataset_checksum != baseline.dataset_checksum:
        raise IncompatibleComparisonError(
            "the baseline was run on different dataset content",
            details={"current": current.dataset_checksum, "baseline": baseline.dataset_checksum},
        )
    if current.suite_fingerprint != baseline.suite_fingerprint:
        raise IncompatibleComparisonError("the baseline used different evaluators, versions or judges")


def _direction(metric: str, delta: float | None, interval: Interval | None) -> Direction:
    if delta is None:
        return Direction.UNCERTAIN
    if interval is None:
        return Direction.UNCHANGED if delta == 0 else Direction.UNCERTAIN
    if interval.low <= 0 <= interval.high:
        return Direction.UNCHANGED
    better = (interval.high < 0) if lower_is_better(metric) else (interval.low > 0)
    return Direction.IMPROVED if better else Direction.REGRESSED


def _metric_delta(metric: str, current: ResultSet, baseline: ResultSet) -> MetricDelta:
    after, before = current.by_case(metric), baseline.by_case(metric)
    shared = sorted(after.keys() & before.keys())
    paired_after = [after[key] for key in shared]
    paired_before = [before[key] for key in shared]
    delta = (sum(paired_after) - sum(paired_before)) / len(shared) if shared else None
    interval = paired_bootstrap_delta(paired_after, paired_before) if shared else None
    return MetricDelta(
        metric=metric,
        current=summarize(current.values(metric)),
        baseline=summarize(baseline.values(metric)),
        paired_cases=len(shared),
        delta=delta,
        interval=interval,
        direction=_direction(metric, delta, interval),
    )


def _case_changes(current: ResultSet, baseline: ResultSet) -> tuple[list[CaseChange], list[CaseChange]]:
    before = {(case.case_key, result.metric): result.status for case in baseline.cases for result in case.metrics}
    regressions: list[CaseChange] = []
    fixes: list[CaseChange] = []
    for case in current.cases:
        for result in case.metrics:
            old = before.get((case.case_key, result.metric))
            if old is None or old == result.status:
                continue
            change = CaseChange(case_key=case.case_key, metric=result.metric, before=old, after=result.status)
            if old is ResultStatus.PASSED and result.status in (ResultStatus.FAILED, ResultStatus.ERROR):
                regressions.append(change)
            elif result.status is ResultStatus.PASSED:
                fixes.append(change)
    return regressions, fixes


def compare(current: ResultSet, baseline: ResultSet) -> Comparison:
    check_compatible(current, baseline)
    metrics = sorted(set(current.metric_names()) | set(baseline.metric_names()))
    regressions, fixes = _case_changes(current, baseline)
    return Comparison(
        metrics=[_metric_delta(metric, current, baseline) for metric in metrics],
        regressions=regressions,
        fixes=fixes,
    )
