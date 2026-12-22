# ADR-012: A local mode that runs the engine without the platform

- **Status:** Accepted
- **Date:** 2026-12-22

## Context

Spec §22 asks for evaluation without deploying the platform. A second storage backend (SQLite)
would double the persistence code.

## Options

1. SQLite backend. Same API locally; two dialects, two migration paths.
2. The engine runs in-process from the CLI or SDK on a JSONL dataset and writes a JSON report.

## Decision

Option 2. `evalops run --local suite.yaml cases.jsonl` uses the same evaluators, judges, comparison
and gate code, with results in a file. `evalops push` uploads a local run to a server later.

## Consequences

Local runs have no tenancy, users or baselines on the server; baselines can be local files.

## Security and operations

Local mode reads credentials from the environment and never stores them in the report.
