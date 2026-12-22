# ADR-010: Gates with four outcomes where missing never passes

- **Status:** Accepted
- **Date:** 2026-12-22

## Context

CI needs a clear answer, and a metric that did not run must not count as a pass (spec §16).

## Options

1. Boolean pass/fail. Hides the difference between "bad" and "not measured".
2. `PASSED`, `FAILED`, `INCONCLUSIVE`, `ERROR`, with per-rule results and exit codes 0 to 3.

## Decision

Option 2. Rules declare `on_missing` (default `fail`), `min_sample` and `hard_fail`. Gate
configuration is copied into each gate evaluation. The engine is independent of GitHub Actions; the
Action is a thin wrapper over the CLI.

## Consequences

Inconclusive results block by default in CI; a gate can allow them explicitly.

## Security and operations

The CLI fetches the gate result from the API, so a tampered local file cannot change the exit code.
