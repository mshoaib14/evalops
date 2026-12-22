# Deployment and operations

EvalOps runs as two processes on one PostgreSQL database: the API and any number of workers.

## Local stack

```bash
docker compose up --build
docker compose run --rm api python scripts/create_organization.py "Acme" support-bot "Support bot"
```

The second command creates an organization, a project and an owner API key, and prints the key
once. API docs are at http://localhost:8000/docs.

## Database roles

`scripts/init-db.sql` runs once per database, as a superuser. It creates three roles:

| Role | Used by | Can |
|---|---|---|
| `evalops_owner` | migrations | own the schema |
| `evalops_app` | API | read and write tenant rows, through row-level security |
| `evalops_worker` | workers | the same, plus `claim_runs` and `sweep_expired_runs` |

Neither runtime role is a superuser or has `BYPASSRLS`. Change the passwords before you deploy
anywhere shared. Run migrations with `EVALOPS_MIGRATION_DATABASE_URL` set to the owner's URL:

```bash
alembic upgrade head
```

## Settings

All settings are environment variables with the `EVALOPS_` prefix.

| Variable | Default | Meaning |
|---|---|---|
| `EVALOPS_ENVIRONMENT` | `development` | `development`, `test` or `production` |
| `EVALOPS_LOG_LEVEL` | `INFO` | |
| `EVALOPS_DATABASE_URL` | local `evalops_app` URL | API: the app role. Worker: the worker role. |
| `EVALOPS_MIGRATION_DATABASE_URL` | none | Migrations only: the owner role |
| `EVALOPS_AUTH_ISSUER` | `http://localhost:9000` | OIDC issuer for people signing in |
| `EVALOPS_AUTH_AUDIENCE` | `evalops-api` | Expected token audience |
| `EVALOPS_AUTH_JWKS_URL` | none | The provider's JWKS. Without it only API keys work. |
| `EVALOPS_AUTH_ALGORITHMS` | `["RS256","ES256"]` | Accepted signing algorithms |
| `EVALOPS_AUTH_ORGANIZATION_CLAIM` | `org_id` | Token claim that names the organization |
| `EVALOPS_AUTH_LEEWAY_SECONDS` | `30` | Clock skew allowed on token times |
| `EVALOPS_ALLOW_INSECURE_HTTP` | `false` | Allow plain `http://` calls to applications |
| `EVALOPS_TRUSTED_INTERNAL_HOSTS` | `[]` | Private hosts the egress guard lets through |
| `EVALOPS_ALLOWED_PYTHON_TARGETS` | `[]` | `module:function` or `module:*` the worker may import |
| `EVALOPS_CREDENTIAL_ENV_PREFIX` | `EVALOPS_SECRET_` | Prefix for secrets named in configurations |
| `EVALOPS_WORKER_BATCH_SIZE` | `8` | Runs claimed per poll |
| `EVALOPS_WORKER_CONCURRENCY` | `8` | Runs in flight per worker |
| `EVALOPS_WORKER_LEASE_SECONDS` | `120` | Lease length; extended while a run works |
| `EVALOPS_WORKER_POLL_SECONDS` | `1.0` | Idle poll interval |

List values are JSON. A secret named `ANTHROPIC_API_KEY` in a judge or integration is read from
`EVALOPS_SECRET_ANTHROPIC_API_KEY` when the call is made; secret values are never stored.

## Outbound calls

Every call to an application, judge provider or hub goes through the egress guard. It resolves the
host on each connection and refuses any address that is not public (loopback, link-local, private
ranges), names such as `localhost` or `*.internal`, credentials in URLs and unix sockets. Hosts on
`EVALOPS_TRUSTED_INTERNAL_HOSTS` are let through, except cloud metadata addresses, which are always
refused. Proxies from the environment are ignored and redirects are not followed.

## Running it

- Health: `GET /healthz` (process up) and `GET /readyz` (database reachable).
- Logs are JSON lines with the request's correlation id. Send `X-Correlation-ID` to set it.
- Requests above 20 MiB get 413; a chunked body without `Content-Length` gets 411.
- Scale workers horizontally. Runs are claimed with `FOR UPDATE SKIP LOCKED`, so two workers
  never take the same run. Each experiment's `max_concurrency` caps its runs in flight.
- A worker that stops leaves leases that expire. The sweep, run by every worker, returns safe
  runs to the queue (backoff 5, 30, 120, 300 seconds) and marks unsafe ones `UNKNOWN_OUTCOME`.
- Cancelling an experiment stops new claims; runs in flight finish or are swept.
- Changes to projects, members, keys, datasets, integrations, judges, suites, experiments,
  baselines, gates and reviews write audit events (`GET /audit-events`).

## Retention

Purging a dataset version removes its case payloads and keeps the version row, checksum and
results. Outputs are stored as the application returned them, after redaction of credentials.
See the [threat model](../security/threat-model.md) for what redaction covers.
