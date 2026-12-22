# ADR-005: Built-in evaluators in a versioned registry; no user code

- **Status:** Proposed
- **Date:** 2026-12-22

## Context

Evaluators decide release outcomes. A scoring change must never be silent, and running arbitrary
user code in the worker is a security risk (spec §19).

## Options

1. Users upload evaluator code. Flexible; needs a sandbox the first release does not have.
2. Built-in evaluators plus operator-installed adapters, each with a name and semantic version.

## Decision

Option 2. Evaluators register by `name` and `version` at import. A suite pins exact versions.
Changing scoring logic requires a version bump, enforced by known-answer fixtures: a fixture whose
expected score changes fails CI unless the version changes too.

## Consequences

Custom metrics in the first release are written as configuration of built-ins (assertions, regex,
JSON Schema, rubric-based judges). A sandboxed custom evaluator is a later decision.

## Security and operations

No code upload endpoint exists. The evaluator list and versions are visible through the API.
