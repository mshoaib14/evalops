# ADR-001: A modular monolith with separate API and worker processes

- **Status:** Accepted
- **Date:** 2026-12-22

## Context

One person builds it; evaluation work is long-running and bursty, while API calls are short.

## Options

1. Microservices per concern (datasets, engine, gates). Clear ownership; network calls and
   distributed state for no measured need.
2. One process doing API and evaluation. Simple; a long experiment competes with API latency.
3. One package, two process types: API and worker.

## Decision

Option 3. The package has inward-pointing layers (`api` → `application` → `domain`, with
`evaluation`, `adapters`, `infrastructure` behind protocols). The API never runs evaluations;
workers never serve HTTP. Both scale on their own.

## Consequences

One image, two commands. Splitting a module out later replaces an in-process call at an
interface that already exists.

## Security and operations

Workers hold application and judge credentials; the API needs only the database and the
identity provider. Scale workers on queue age, the API on request latency.
