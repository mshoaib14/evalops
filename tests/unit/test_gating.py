from evalops.domain.experiments import RunStatus
from evalops.domain.gates import GateDefinition, GateOutcome
from evalops.evaluation.calibration import CalibrationStatus
from evalops.evaluation.gating import evaluate_gate
from evalops.evaluation.results import EvaluatorRef
from tests.helpers import result_set, uniform


def gate(*conditions: dict[str, object], **options: object) -> GateDefinition:
    return GateDefinition.model_validate({"name": "release", "conditions": list(conditions), **options})


RECALL = {"id": "recall", "metric": "rag.recall_at_k", "operator": "gte", "threshold": 0.8}


def test_pass_and_fail_on_the_mean() -> None:
    assert evaluate_gate(gate(RECALL), result_set(uniform("rag.recall_at_k", [0.9] * 5))).outcome is GateOutcome.PASSED
    assert evaluate_gate(gate(RECALL), result_set(uniform("rag.recall_at_k", [0.5] * 5))).outcome is GateOutcome.FAILED


def test_a_missing_metric_never_passes() -> None:
    results = result_set(uniform("rag.mrr", [1.0] * 5))
    assert evaluate_gate(gate(RECALL), results).outcome is GateOutcome.FAILED
    lenient = {**RECALL, "on_missing": "inconclusive"}
    assert evaluate_gate(gate(lenient), results).outcome is GateOutcome.INCONCLUSIVE


def test_small_samples_are_inconclusive() -> None:
    rule = {**RECALL, "min_sample": 30}
    report = evaluate_gate(gate(rule), result_set(uniform("rag.recall_at_k", [1.0] * 10)))
    assert report.outcome is GateOutcome.INCONCLUSIVE
    assert (
        evaluate_gate(gate(rule, allow_inconclusive=True), result_set(uniform("rag.recall_at_k", [1.0] * 10))).outcome
        is GateOutcome.PASSED
    )


def test_baseline_delta_and_incompatible_baseline() -> None:
    rule = {
        "id": "no-drop",
        "metric": "rag.recall_at_k",
        "operator": "gte",
        "threshold": -0.01,
        "compare_to": "baseline_delta",
    }
    baseline = result_set(uniform("rag.recall_at_k", [0.9] * 5))
    worse = result_set(uniform("rag.recall_at_k", [0.7] * 5))
    assert evaluate_gate(gate(rule), worse, baseline).outcome is GateOutcome.FAILED
    assert evaluate_gate(gate(rule), worse).outcome is GateOutcome.FAILED
    other_dataset = result_set(uniform("rag.recall_at_k", [0.9] * 5), checksum="different")
    assert evaluate_gate(gate(rule), worse, other_dataset).outcome is GateOutcome.ERROR
    other_suite = result_set(
        uniform("rag.recall_at_k", [0.9] * 5), evaluators=[EvaluatorRef(name="rag.retrieval", version="2.0.0")]
    )
    assert evaluate_gate(gate(rule), worse, other_suite).outcome is GateOutcome.ERROR


def test_hard_rule_fails_the_gate_even_inside_an_any_group() -> None:
    leak = {
        "id": "no-leak",
        "metric": "security.secret_leak",
        "aggregation": "failed_count",
        "operator": "eq",
        "threshold": 0,
        "hard_fail": True,
    }
    group = {"combine": "any", "conditions": [RECALL, leak]}
    results = result_set(
        {f"c{i}": {"rag.recall_at_k": 1.0, "security.secret_leak": 1.0 if i else 0.0} for i in range(5)}
    )
    report = evaluate_gate(gate(group), results)
    assert report.outcome is GateOutcome.FAILED
    assert "no-leak" in report.reason


def test_any_group_passes_when_one_rule_passes() -> None:
    mrr = {"id": "mrr", "metric": "rag.mrr", "operator": "gte", "threshold": 0.5}
    results = result_set({f"c{i}": {"rag.recall_at_k": 0.1, "rag.mrr": 0.9} for i in range(5)})
    assert evaluate_gate(gate({"combine": "any", "conditions": [RECALL, mrr]}), results).outcome is GateOutcome.PASSED


def test_failed_runs_above_the_limit_fail_the_gate() -> None:
    statuses = {"case-000": RunStatus.UNKNOWN_OUTCOME}
    results = result_set(uniform("rag.recall_at_k", [1.0] * 5), statuses=statuses)
    assert evaluate_gate(gate(RECALL, max_failed_runs=0), results).outcome is GateOutcome.FAILED


def test_uncalibrated_judge_fails_a_rule_that_needs_one() -> None:
    rule = {
        "id": "correct",
        "metric": "model.correctness",
        "operator": "gte",
        "threshold": 0.5,
        "require_calibrated_judge": True,
    }
    results = result_set(uniform("model.correctness", [1.0] * 5))
    for case_result in results.cases:
        for item in case_result.metrics:
            item.provenance = item.provenance.model_copy(update={"judge": "grader@1.0.0"})
    weak = {"grader@1.0.0": CalibrationStatus.WEAK}
    assert evaluate_gate(gate(rule), results, calibration=weak).outcome is GateOutcome.FAILED
    good = {"grader@1.0.0": CalibrationStatus.CALIBRATED}
    assert evaluate_gate(gate(rule), results, calibration=good).outcome is GateOutcome.PASSED
