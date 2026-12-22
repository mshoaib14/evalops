# ADR-013: The MCP Integration Hub as an optional trace source

- **Status:** Accepted
- **Date:** 2026-12-22

## Context

Agents that call tools through the hub leave a governed execution record per call. EvalOps must
work without the hub (spec §2).

## Options

1. EvalOps calls MCP servers itself. Duplicates the hub; out of scope.
2. EvalOps reads the hub's execution records for a case, by correlation id, through an adapter.

## Decision

Option 2. The agent sends one `X-Correlation-ID` per case. The adapter reads the matching
executions and maps them to tool spans with policy and approval state.

## Consequences

No dependency on the hub's code or the MCP SDK. A hub change (the filter) lands before the adapter.

## Security and operations

The adapter uses a read-only hub token; it never sends tool calls.

## As built

The hub's execution list filters by status only. The adapter reads the latest 200 executions and
matches the correlation id itself, so a case must be evaluated while its executions are still in
that window. A `correlation_id` filter on the hub would remove the limit; the adapter does not
depend on it. OTLP spans exported by the hub are ingested through the normal OTLP route.
