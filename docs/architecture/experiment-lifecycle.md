# Experiment lifecycle

## Experiment states

```mermaid
stateDiagram-v2
    [*] --> CREATED
    CREATED --> QUEUED: runs created for every case
    CREATED --> FAILED: suite invalid for the dataset
    QUEUED --> RUNNING: first run claimed
    QUEUED --> CANCELLED
    RUNNING --> COMPLETED: every run terminal
    RUNNING --> CANCELLING: cancel requested
    CANCELLING --> CANCELLED: in-flight runs settled
    RUNNING --> FAILED: experiment-level fault (dataset purged, integration removed)
```

`COMPLETED` means every case reached a terminal state. The experiment stores counts per run
status; whether failed cases are acceptable is the gate's job.

## Run states (one per case)

```mermaid
stateDiagram-v2
    [*] --> PENDING
    PENDING --> CLAIMED: worker takes the lease
    CLAIMED --> EXECUTING: application called
    EXECUTING --> EVALUATING: output stored
    EVALUATING --> SUCCEEDED: all evaluators returned
    EXECUTING --> FAILED: application error, timeout
    CLAIMED --> PENDING: lease expired before the call
    EXECUTING --> PENDING: lease expired, side_effects none or idempotent
    EXECUTING --> UNKNOWN_OUTCOME: lease expired, side_effects unsafe
    EVALUATING --> EVALUATING: lease expired, re-run missing evaluators
    PENDING --> CANCELLED
    CLAIMED --> CANCELLED
```

`SUCCEEDED` means the case produced an output and every evaluator returned a result, including
results with status `failed` or `error`. `FAILED` means the application did not produce an output.

## Workers and leases

- Workers claim runs with `SELECT ... FOR UPDATE SKIP LOCKED`, set `lease_owner` and
  `lease_expires_at`, and extend the lease while working.
- Each stage commits before the next starts: the output snapshot is stored before any evaluator
  runs, and each evaluator's result is stored as it finishes. A restart loses at most the stage in flight.
- A sweeper returns expired leases to the state allowed by the table above.
- Concurrency is bounded two ways: per worker (`EVALOPS_WORKER_CONCURRENCY`) and per experiment
  (`max_concurrency`, enforced inside `claim_runs` by counting the experiment's active leases).
  A limit per organization and provider is not built; two experiments against one provider share
  its rate limit and rely on the provider's 429 and the retry policy.
- Results are unique on `(run, evaluator version, metric)`, so a re-run evaluator cannot write twice.

## Retries

| Failure | Retried? |
|---|---|
| Judge provider timeout, `429`, `5xx` | Yes, with backoff and jitter, up to the judge's retry count |
| Judge returns invalid JSON | One repair attempt, then `error` |
| Application timeout or error, `side_effects: none` or `idempotent` | Up to the suite's retry count |
| Application timeout or error, `side_effects: unsafe` | Never. `FAILED` or `UNKNOWN_OUTCOME` |
| Evaluator exception | No. Result `error` with the category |

## Cancellation

`POST /experiments/{id}/cancel` moves `PENDING` and `CLAIMED` runs to `CANCELLED` at once and the
experiment to `CANCELLING`. Workers check the flag between stages, so an in-flight application call
finishes and is recorded, then the run stops. When no run is in flight the experiment is `CANCELLED`.

## Idempotency

- `POST /experiments` accepts an `Idempotency-Key` header, unique per project. A repeat returns
  the first experiment.
- Runs are created in one transaction with the experiment move to `QUEUED`, unique on
  `(experiment, case)`.
- The GitHub Action passes the commit SHA and suite as the key, so a re-run job reuses the experiment.

## Budgets

Each experiment has a token and cost budget. The engine reserves the judge's token budget before a
call and settles the real usage after. When the reservation would exceed the budget, the result is
`skipped` with reason `budget`, and gates treat it as missing.

## What is stored for reproducibility

Dataset version and checksum, evaluator versions and configs, judge configurations, the
integration config snapshot (without secrets), the pricing rows used, the worker's package version
and the random seed for statistics. A report is always rendered from these stored rows.
