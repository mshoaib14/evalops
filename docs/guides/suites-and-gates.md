# Suites and gates

A suite says what to run, how to score it and what counts as releasable. Paths are relative to the
suite file.

```yaml
name: help-center-v2
dataset: cases.jsonl
application:
  kind: python                     # python, http or recorded
  target: my_app.evaluation:answer
evaluators:
  - name: rag.retrieval
    version: 1.0.0
    config: {k: 3}
  - name: general.required_points
    version: 1.0.0
baseline: results/main.json        # optional: a result set to compare with
concurrency: 4
gate:
  name: retrieval-release
  conditions:
    - id: recall-floor
      metric: rag.recall_at_k
      aggregation: mean
      operator: gte
      threshold: 0.9
      min_sample: 30
    - id: no-recall-regression
      metric: rag.recall_at_k
      compare_to: baseline_delta
      operator: gte
      threshold: 0
```

Run it with `evalops run suite.yaml -o results.json --report report.md`.

## Applications

| Kind | What it calls |
|---|---|
| `python` | A function `module:function`, sync or async, called with the case input (or with the input and the case, if it takes two arguments). It returns a string, a dict or an `ApplicationOutput`. The module must be on `EVALOPS_ALLOWED_PYTHON_TARGETS` (`module:*` allows every function in it). |
| `http` | An endpoint, with a JSON body template (`{{input.question}}`) and a response mapping for the answer, retrieved items, citations, trace and token counts. Credentials go in `auth` as a secret name. |
| `recorded` | A JSONL file of outputs from an earlier run. Useful for scoring without calling anything. |

`side_effects` is `none`, `idempotent` or `unsafe`. Local runs default to `none`; server integrations
default to `unsafe`. Unsafe calls are never retried: an interrupted case ends `UNKNOWN_OUTCOME`.

## Gate rules

| Field | Values |
|---|---|
| `aggregation` | `mean`, `median`, `p95`, `min`, `max`, `sum`, `pass_rate`, `failed_count` |
| `operator` | `gte`, `gt`, `lte`, `lt`, `eq`, `ne` |
| `compare_to` | `absolute` (default) or `baseline_delta` |
| `min_sample` | Fewer scored cases than this makes the rule `INCONCLUSIVE` |
| `on_missing` | `fail` (default) or `inconclusive` when the metric has no results |
| `hard_fail` | A failed hard rule fails the gate whatever the other rules say |
| `require_calibrated_judge` | Results from a judge that is not `calibrated` count as missing |

Rules combine with `combine: all` or `any`, and can be nested in groups. `max_failed_runs` fails the
gate when too many cases errored or ended unknown.

| Outcome | Exit code |
|---|---|
| `PASSED` | 0 |
| `FAILED` | 1 |
| `INCONCLUSIVE` | 2 |
| `ERROR` | 3 |

A missing metric never passes.

## Comparison

`evalops compare current.json baseline.json` pairs cases by key and reports, per metric, the change,
a 95% bootstrap interval (10,000 resamples, fixed seed) and a reading: `improved`, `regressed`,
`unchanged` or `uncertain`. Below 30 paired cases there is no interval and the reading is
`uncertain`. The report lists every case that went from passed to failed.
