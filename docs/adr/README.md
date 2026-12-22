# Architecture decision records

All records were accepted on 22 Dec 2026 with the owner's approval of the architecture review.
Where the build differs from the original text, the record carries an **As built** section.

| ADR | Decision | Status |
|---|---|---|
| [ADR-001](001-modular-monolith.md) | A modular monolith with separate API and worker processes | Accepted |
| [ADR-002](002-postgresql-job-leases.md) | PostgreSQL leases on run rows instead of a separate queue | Accepted |
| [ADR-003](003-canonical-model-and-adapters.md) | EvalOps' own evaluation model; outside frameworks as optional adapters | Accepted |
| [ADR-004](004-immutable-dataset-versions.md) | Immutable, content-addressed dataset versions | Accepted |
| [ADR-005](005-evaluator-registry.md) | Built-in evaluators in a versioned registry; no user code | Accepted |
| [ADR-006](006-judge-configuration-and-calibration.md) | Judges as versioned configurations with calibration tracked separately | Accepted |
| [ADR-007](007-case-level-execution.md) | Case-level stages with no automatic retry of unsafe side effects | Accepted |
| [ADR-008](008-canonical-trace-model.md) | One canonical span tree, mapped from OTLP and the MCP hub | Accepted |
| [ADR-009](009-baseline-comparison.md) | Baselines with explicit compatibility and paired statistics | Accepted |
| [ADR-010](010-gate-semantics.md) | Gates with four outcomes where missing never passes | Accepted |
| [ADR-011](011-tenancy-and-access.md) | Row-level security for tenants; user tokens and project API keys for access | Accepted |
| [ADR-012](012-local-mode.md) | A local mode that runs the engine without the platform | Accepted |
| [ADR-013](013-mcp-hub-interoperability.md) | The MCP Integration Hub as an optional trace source | Accepted |
