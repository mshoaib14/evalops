# ADR-002: PostgreSQL leases on run rows instead of a separate queue

- **Status:** Accepted
- **Date:** 2026-12-22

## Context

Every case becomes a run row with a status anyway. Workers must survive restarts without losing
or duplicating work (spec §12).

## Options

1. Redis queue (arq, taskiq). Fast; a second store whose loss loses queued work, and job state
   separate from run state.
2. procrastinate 3.12.0. PostgreSQL-backed and mature; requires `psycopg[pool]` next to asyncpg, and
   its job rows duplicate run rows.
3. Claim run rows directly with `FOR UPDATE SKIP LOCKED` and a lease.

## Decision

Option 3. A run row carries `status`, `attempt`, `lease_owner`, `lease_expires_at`. Workers claim
in small batches, extend leases while working and commit after each stage. A sweeper returns expired
leases according to the run's state and its integration's `side_effects` (see experiment lifecycle).

## Consequences

One state machine, one store, one transaction for "claim and mark". Throughput is bounded by
PostgreSQL; at the expected scale (thousands of runs per experiment) that is not the limit. Revisit
when queue age at p95 exceeds a minute under normal load.

## Security and operations

No broker to secure or back up. Queue depth and age are SQL queries, exported as metrics.
