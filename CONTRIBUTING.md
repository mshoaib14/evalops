# Contributing

## Setup

```bash
uv sync
uv run pre-commit install
psql -d evalops_test -f scripts/init-db.sql   # once, as a PostgreSQL superuser
```

The integration tests use `evalops_test` on `localhost:5432` with the roles from `scripts/init-db.sql`.
Point them elsewhere with `EVALOPS_TEST_OWNER_URL`, `EVALOPS_TEST_APP_URL` and `EVALOPS_TEST_WORKER_URL`.
Without a reachable database they are skipped.

## Before a pull request

```bash
uv run ruff format . && uv run ruff check . && uv run mypy src apps examples && uv run pytest
./scripts/run-examples.sh
```

CI runs the same checks plus a migration round-trip, `alembic check`, coverage (80% minimum),
a dependency audit and an image build.

## Code style

- Small functions with clear names; ruff enforces complexity and size limits.
- Fixed values live in `core/constants.py`; deployment values in `Settings`.
- A new evaluator states its version, the case fields it needs and the metrics it returns.
  Changing what an evaluator computes means a new version, so old results stay comparable.
- Security decisions are explicit and tested, including the failure path.
- Architectural changes come with an ADR in `docs/adr/`.

## Commits

Conventional commits: `feat:`, `fix:`, `docs:`, `test:`, `refactor:`, `chore:`.
