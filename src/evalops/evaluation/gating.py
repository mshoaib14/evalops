"""Evaluates a quality gate against a result set. A missing metric never passes."""

import operator as op
from collections.abc import Callable, Mapping

from pydantic import BaseModel

from evalops.core.errors import IncompatibleComparisonError
from evalops.domain.evaluation import ResultStatus
from evalops.domain.gates import Aggregation, GateDefinition, GateGroup, GateOutcome, GateRule, Operator
from evalops.evaluation.calibration import CalibrationStatus
from evalops.evaluation.compare import check_compatible
from evalops.evaluation.results import ResultSet
from evalops.evaluation.statistics import percentile, summarize

_OPERATORS: dict[Operator, Callable[[float, float], bool]] = {
    "gte": op.ge,
    "gt": op.gt,
    "lte": op.le,
    "lt": op.lt,
    "eq": op.eq,
    "ne": op.ne,
}
_SEVERITY = [GateOutcome.FAILED, GateOutcome.ERROR, GateOutcome.INCONCLUSIVE, GateOutcome.PASSED]


class RuleResult(BaseModel):
    rule_id: str
    metric: str
    outcome: GateOutcome
    observed: float | None
    threshold: float
    sample: int
    reason: str
    hard_fail: bool = False


class GateReport(BaseModel):
    gate: str
    outcome: GateOutcome
    reason: str
    rules: list[RuleResult]


def aggregate(results: ResultSet, metric: str, aggregation: Aggregation) -> tuple[float | None, int]:
    if aggregation in ("pass_rate", "failed_count"):
        counts = results.counts(metric)
        measured = counts[ResultStatus.PASSED] + counts[ResultStatus.FAILED]
        if aggregation == "failed_count":
            return float(counts[ResultStatus.FAILED] + counts[ResultStatus.ERROR]), measured
        return (counts[ResultStatus.PASSED] / measured if measured else None), measured
    values = results.values(metric)
    if not values:
        return None, 0
    summary = summarize(values)
    picked = {
        "mean": summary.mean,
        "median": summary.median,
        "p95": percentile(values, 95),
        "min": summary.minimum,
        "max": summary.maximum,
        "sum": sum(values),
    }[aggregation]
    return picked, len(values)


class _RuleContext:
    def __init__(
        self, current: ResultSet, baseline: ResultSet | None, calibration: Mapping[str, CalibrationStatus]
    ) -> None:
        self.current = current
        self.baseline = baseline
        self.calibration = calibration


def _result(rule: GateRule, outcome: GateOutcome, reason: str, observed: float | None, sample: int) -> RuleResult:
    return RuleResult(
        rule_id=rule.id,
        metric=rule.metric,
        outcome=outcome,
        observed=observed,
        threshold=rule.threshold,
        sample=sample,
        reason=reason,
        hard_fail=rule.hard_fail,
    )


def _uncalibrated_judges(rule: GateRule, context: _RuleContext) -> list[str]:
    judges = {result.provenance.judge for result in context.current.results(rule.metric) if result.provenance.judge}
    return sorted(j for j in judges if context.calibration.get(j) is not CalibrationStatus.CALIBRATED)


def _observed(rule: GateRule, context: _RuleContext) -> tuple[float | None, int, str]:
    value, sample = aggregate(context.current, rule.metric, rule.aggregation)
    if rule.compare_to == "absolute" or value is None:
        return value, sample, ""
    if context.baseline is None:
        return None, sample, "no baseline to compare with"
    base, _ = aggregate(context.baseline, rule.metric, rule.aggregation)
    if base is None:
        return None, sample, "the baseline has no value for this metric"
    return value - base, sample, f" (current {value:.4g}, baseline {base:.4g})"


def evaluate_rule(rule: GateRule, context: _RuleContext) -> RuleResult:
    if rule.require_calibrated_judge:
        weak = _uncalibrated_judges(rule, context)
        if weak:
            return _result(rule, GateOutcome.FAILED, f"judge not calibrated: {', '.join(weak)}", None, 0)
    observed, sample, note = _observed(rule, context)
    if observed is None:
        outcome = GateOutcome.FAILED if rule.on_missing == "fail" else GateOutcome.INCONCLUSIVE
        return _result(rule, outcome, note or "metric was not measured", None, sample)
    if sample < rule.min_sample:
        return _result(
            rule, GateOutcome.INCONCLUSIVE, f"{sample} cases, at least {rule.min_sample} needed", None, sample
        )
    passed = _OPERATORS[rule.operator](observed, rule.threshold)
    reason = f"{rule.aggregation} {observed:.4g} {rule.operator} {rule.threshold:g}{note}"
    return _result(rule, GateOutcome.PASSED if passed else GateOutcome.FAILED, reason, observed, sample)


def combine(outcomes: list[GateOutcome], mode: str) -> GateOutcome:
    if not outcomes:
        return GateOutcome.ERROR
    if mode == "any" and GateOutcome.PASSED in outcomes:
        return GateOutcome.PASSED
    if mode == "any":
        return GateOutcome.INCONCLUSIVE if GateOutcome.INCONCLUSIVE in outcomes else GateOutcome.FAILED
    return min(outcomes, key=_SEVERITY.index)


def _evaluate_group(
    conditions: list[GateRule | GateGroup], mode: str, context: _RuleContext, sink: list[RuleResult]
) -> GateOutcome:
    outcomes: list[GateOutcome] = []
    for condition in conditions:
        if isinstance(condition, GateRule):
            result = evaluate_rule(condition, context)
            sink.append(result)
            outcomes.append(result.outcome)
        else:
            outcomes.append(_evaluate_group(condition.conditions, condition.combine, context, sink))
    return combine(outcomes, mode)


def _final(outcome: GateOutcome, definition: GateDefinition, rules: list[RuleResult], failed_runs: int) -> GateReport:
    hard = [rule.rule_id for rule in rules if rule.hard_fail and rule.outcome is GateOutcome.FAILED]
    if hard:
        return GateReport(
            gate=definition.name, outcome=GateOutcome.FAILED, reason=f"hard rule failed: {hard}", rules=rules
        )
    if definition.max_failed_runs is not None and failed_runs > definition.max_failed_runs:
        reason = f"{failed_runs} cases failed to run, at most {definition.max_failed_runs} allowed"
        return GateReport(gate=definition.name, outcome=GateOutcome.FAILED, reason=reason, rules=rules)
    if outcome is GateOutcome.INCONCLUSIVE and definition.allow_inconclusive:
        reason = "inconclusive rules allowed by this gate"
        return GateReport(gate=definition.name, outcome=GateOutcome.PASSED, reason=reason, rules=rules)
    failing = [rule.rule_id for rule in rules if rule.outcome is not GateOutcome.PASSED]
    reason = "all rules passed" if outcome is GateOutcome.PASSED else f"rules not passed: {failing}"
    return GateReport(gate=definition.name, outcome=outcome, reason=reason, rules=rules)


def evaluate_gate(
    definition: GateDefinition,
    current: ResultSet,
    baseline: ResultSet | None = None,
    calibration: Mapping[str, CalibrationStatus] | None = None,
) -> GateReport:
    if baseline is not None:
        try:
            check_compatible(current, baseline)
        except IncompatibleComparisonError as exc:
            return GateReport(gate=definition.name, outcome=GateOutcome.ERROR, reason=exc.message, rules=[])
    context = _RuleContext(current, baseline, calibration or {})
    rules: list[RuleResult] = []
    outcome = _evaluate_group(definition.conditions, definition.combine, context, rules)
    return _final(outcome, definition, rules, current.failed_runs())
