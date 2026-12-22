# Architecture decision records

All records are **Proposed** until the architecture review is approved.

| ADR | Decision | Status |
|---|---|---|
| [ADR-001](001-modular-monolith.md) | A modular monolith with separate API and worker processes | Proposed |
| [ADR-002](002-postgresql-job-leases.md) | PostgreSQL leases on run rows instead of a separate queue | Proposed |
| [ADR-003](003-canonical-model-and-adapters.md) | EvalOps' own evaluation model; outside frameworks as optional adapters | Proposed |
| [ADR-004](004-immutable-dataset-versions.md) | Immutable, content-addressed dataset versions | Proposed |
| [ADR-005](005-evaluator-registry.md) | Built-in evaluators in a versioned registry; no user code | Proposed |
| [ADR-006](006-judge-configuration-and-calibration.md) | Judges as versioned configurations with calibration tracked separately | Proposed |
| [ADR-007](007-case-level-execution.md) | Case-level stages with no automatic retry of unsafe side effects | Proposed |
| [ADR-008](008-canonical-trace-model.md) | One canonical span tree, mapped from OTLP and the MCP hub | Proposed |
| [ADR-009](009-baseline-comparison.md) | Baselines with explicit compatibility and paired statistics | Proposed |
| [ADR-010](010-gate-semantics.md) | Gates with four outcomes where missing never passes | Proposed |
| [ADR-011](011-tenancy-and-access.md) | Row-level security for tenants; user tokens and project API keys for access | Proposed |
| [ADR-012](012-local-mode.md) | A local mode that runs the engine without the platform | Proposed |
| [ADR-013](013-mcp-hub-interoperability.md) | The MCP Integration Hub as an optional trace source | Proposed |
