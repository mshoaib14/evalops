# Blocking a release in CI

The gate's outcome is the process exit code, so any CI system can block on it.

| Outcome | Exit code | Usual handling |
|---|---|---|
| `PASSED` | 0 | merge |
| `FAILED` | 1 | block; the report names the failed rules and the cases that regressed |
| `INCONCLUSIVE` | 2 | block or warn; too few cases, or a metric was missing where `on_missing: inconclusive` |
| `ERROR` | 3 | block; the run itself failed |

## Local mode

The suite runs inside the CI job against your application, with no server. Keep the main branch's
result set as the baseline (an artifact, or a file in the repository) and point `baseline:` at it.

```bash
evalops run evals/suite.yaml -o results.json --report report.md
```

[`examples/github-actions/evalops-gate.yml`](../../examples/github-actions/evalops-gate.yml) is a
complete GitHub Actions workflow: it runs the suite on every pull request, posts the report to
the job summary and fails the job when the gate does not pass.

## Server mode

The job pushes the dataset, starts an experiment keyed by the commit SHA, waits, and evaluates the
gate against the active baseline:

```bash
export EVALOPS_URL=https://evalops.example.com EVALOPS_TOKEN=$EVALOPS_API_KEY
EXPERIMENT=$(evalops server experiment --project "$PROJECT" --suite "$SUITE" \
  --dataset-version "$VERSION" --integration "$INTEGRATION" --idempotency-key "$GITHUB_SHA" | cut -d" " -f1)
evalops server gate --project "$PROJECT" --gate "$GATE" --experiment "$EXPERIMENT" --baseline main
evalops server report --project "$PROJECT" --experiment "$EXPERIMENT" --baseline main --out report.md
```

Use a key with the `engineer` role. A retried job reuses the same experiment because the
idempotency key is the same.

## Recorded judges

Model-based metrics in CI cost money and vary between calls. Record judge replies once with
`record: true`, commit the recordings, and replay them on pull requests. A changed prompt or model
misses the recording and ends in an error result instead of reusing an old answer.
