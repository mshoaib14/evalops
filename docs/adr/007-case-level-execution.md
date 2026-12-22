# ADR-007: Case-level stages with no automatic retry of unsafe side effects

- **Status:** Accepted
- **Date:** 2026-12-22

## Context

An agent under test may write to outside systems (the spec's MCP agent scenario: a GitHub issue through the MCP
hub). A worker crash during that call leaves the outcome unknown.

## Options

1. Retry any interrupted case. Simple; duplicates writes.
2. Never retry anything. Safe; transient provider errors fail whole cases.
3. Each integration declares `side_effects`; retries follow it.

## Decision

Option 3. `none` and `idempotent` cases are retried within limits. `unsafe` cases are never re-run
automatically; an interrupted call ends `UNKNOWN_OUTCOME`. Judge calls are always safe to retry.

## Consequences

A gate sees `UNKNOWN_OUTCOME` as missing results, so it cannot pass silently.

## Security and operations

The default for a new integration is `unsafe`; a user must opt in to retries.
