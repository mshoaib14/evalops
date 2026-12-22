# ADR-013: The MCP Integration Hub as an optional trace source

- **Status:** Proposed
- **Date:** 2026-12-22

## Context

Agents that call tools through the hub leave a governed execution record per call. EvalOps must
work without the hub (spec §2).

## Options

1. EvalOps calls MCP servers itself. Duplicates the hub; out of scope.
2. EvalOps reads the hub's execution records for a case, by correlation id, through an adapter.

## Decision

Option 2. The agent sends one `X-Correlation-ID` per case. The adapter reads the matching
executions and maps them to tool spans with policy and approval state. Until the hub offers a
`correlation_id` filter on its execution list, the adapter uses the hub's OTLP spans.

## Consequences

No dependency on the hub's code or the MCP SDK. A hub change (the filter) lands before the adapter.

## Security and operations

The adapter uses a read-only hub token; it never sends tool calls.
