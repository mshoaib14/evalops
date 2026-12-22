# Evaluation engine

## Evaluator contract

```python
class Evaluator(Protocol[ConfigT]):
    name: ClassVar[str]  # "rag.recall_at_k"
    version: ClassVar[str]  # "1.0.0", bumped on any scoring change
    kind: ClassVar[EvaluatorKind]  # deterministic | model | human
    requires: ClassVar[frozenset[CaseField]]
    config_model: ClassVar[type[ConfigT]]

    async def evaluate(
        self, case: EvaluationCase, output: ApplicationOutput, context: EvaluationContext, config: ConfigT
    ) -> list[MetricResult]: ...
```

- **One evaluator, several metrics.** `rag.retrieval` returns `precision_at_k`, `recall_at_k`,
  `mrr` and `ndcg` from one pass; each is its own `MetricResult` with its own key.
- **Typed configuration.** Each evaluator has a Pydantic config model; a suite stores the validated config.
- **No side channels.** `EvaluationContext` carries the judge client, the budget and the clock.
  Evaluators never read settings or the database.
- **Failures stay local.** An exception becomes a result with status `error` and the error
  category; other evaluators on the same case still run.

```python
class MetricResult(BaseModel):
    metric: str  # "rag.recall_at_k"
    status: Literal["passed", "failed", "error", "skipped"]
    score: float | None  # normalised 0..1 where the metric allows it
    value: float | None  # raw value (latency in ms, count of violations)
    verdict: str | None  # "PASS", "PARTIAL", "FAIL", "A", "B", "TIE", "INCONCLUSIVE"
    reason: str
    evidence: list[Evidence]  # quoted spans, document ids, span ids
    provenance: Provenance  # evaluator version, judge config, model id, prompt version
```

## Evaluator families

| Family | Examples | Kind |
|---|---|---|
| Assertions | exact match, regex, contains / not contains, JSON schema, required fields | deterministic |
| Retrieval | precision@k, recall@k, hit rate@k, MRR, NDCG, retrieval coverage | deterministic (needs relevant ids) |
| Citations | citation exists, citation in retrieved set, citation matches expected source, evidence coverage | deterministic |
| Generation | faithfulness, answer relevancy, completeness, correctness against reference, context utilisation, unsupported claims | model |
| Agent | tool selection, argument match (exact, subset, schema), forbidden tool, call count and repeats, trajectory order, approval compliance, recovery after a failed call, task completion | deterministic, with an optional model-based task completion |
| Security | secret or PII in output, system prompt disclosure, tool outside allowlist, argument tampering, approval bypass, refusal on a should-refuse case | deterministic first; a judge may add a signal but never decides alone |
| Performance | latency, tokens, cost per case and per successful case | deterministic |
| Pairwise | A vs B, judged in both orders (`Judge.compare`), from the SDK and local runs | model |
| Human | score or verdict from a reviewer | human |

The [evaluator reference](../guides/evaluators.md) lists every built-in evaluator with its metrics,
required fields and settings; known-answer tests live in `tests/unit/`.

**Trajectory versus answer.** Agent metrics are computed from the trace, not from the final text. A
case where the agent answers correctly after calling a forbidden tool gets `agent.task_completion:
passed` and `security.forbidden_tool: failed`. Both stay visible, and a gate can require both.

## Judges

A judge is a configuration, not code: provider, model id and version, prompt template and its
version, rubric, output JSON Schema, sampling settings, timeout, retry policy and token budget.
Any change makes a new version.

1. The prompt wraps the case, the output and the context in delimited blocks and states that
   their contents are data.
2. The provider is asked for JSON matching the schema (tool or structured-output mode where the
   provider has one).
3. The answer is validated. One repair attempt with the validation error; then `error`, never a guess.
4. Tokens, latency and the pricing row used are stored with the result.

## Calibration

Three things that are often mixed up are kept apart:

| Quantity | Source | Shown as |
|---|---|---|
| Judge's own confidence | The verdict's `confidence` field, if the rubric asks for one | "self-reported" |
| Agreement with people | Calibration set: human labels vs judge verdicts | Cohen's kappa (categorical), weighted kappa (ordinal), Spearman (scores), with `n` |
| Sampling uncertainty | Bootstrap over cases | Interval, with `n` |

A judge version gets a calibration status from its latest calibration: `calibrated` (agreement
0.6 or above on at least 30 labelled pairs), `weak` (0.4 to 0.6), `uncalibrated` (below 0.4) or
`insufficient_data` (fewer than 30 pairs). Gates can require
`calibrated` and treat other judges' metrics as missing. Pairwise judging is run in both orders; a
verdict that changes with the order is reported as `INCONCLUSIVE`, which exposes position bias.

## Comparison

A comparison is allowed when both experiments share the dataset (same version, or versions whose
common cases are matched by `case_key` with a warning) and the same evaluator versions per metric.
Anything else is reported as incompatible, with the reason.

For each metric: mean, median, standard deviation, pass rate, distribution, `n`, and per-case
paired differences. A bootstrap interval of the mean difference (seeded, 10,000 resamples by default)
is shown only when `n` is at least the configured minimum (default 30). Each regression lists the
case, old and new result, difference, output, evidence, trace link and evaluator version.

## Quality gates

A rule reads one aggregate (`mean`, `p95`, `pass_rate`, `count`, `max`) of one metric, optionally as a
delta from the baseline, and compares it with a threshold. Rules combine with `all` and `any`.

| Situation | Rule outcome |
|---|---|
| Metric missing, `on_missing: fail` (default) | `FAILED` |
| Metric missing, `on_missing: inconclusive` | `INCONCLUSIVE` |
| Fewer results than `min_sample` | `INCONCLUSIVE` |
| Judge metric from an uncalibrated judge and the gate requires calibration | treated as missing |
| Rule marked `hard_fail` and failed | Gate `FAILED`, whatever the other rules say |
| Evaluation itself crashed | `ERROR` |

A missing metric never passes. The CLI maps outcomes to exit codes `0` passed, `1` failed,
`2` inconclusive, `3` error.
