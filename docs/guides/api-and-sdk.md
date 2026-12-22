# API and SDK

The API lives under `/api/v1`. The full schema is at `/docs` on a running server.

## Access

Automation uses project API keys (`Authorization: Bearer eo_...`). People sign in through your
OIDC provider; the token's `org_id` claim names their organization. Keys are stored as hashes and
shown once, when created.

| Role | Can |
|---|---|
| `viewer` | read |
| `reviewer` | read, add reviews |
| `engineer` | read, write datasets and suites, run experiments, evaluate gates, send traces, add reviews |
| `project_admin` | everything in the project, including members, keys, baselines and gates |

Organization owners hold every scope on every project. Each organization's rows are isolated by
row-level security in PostgreSQL, below the application code: a request for another
organization's object gets 404.

Errors share one shape, `{"error": {"category", "message", "details"}}`, and every response carries
an `X-Correlation-ID` header that matches the server log.

## A release check

```python
from pathlib import Path

from evalops.sdk.client import AsyncEvalOps

async with AsyncEvalOps("https://evalops.example.com", token) as client:
    version = await client.import_cases(project, dataset, Path("cases.jsonl").read_text())
    experiment = await client.start_experiment(
        project,
        {
            "name": "pr-1432",
            "suite_id": suite,
            "dataset_version_id": version["id"],
            "integration_id": integration,
            "max_concurrency": 8,
        },
        idempotency_key=commit_sha,
    )
    finished = await client.wait(project, experiment["id"])
    gate = await client.evaluate_gate(project, gate_id, experiment["id"], baseline="main")
    print(await client.report(project, experiment["id"], "markdown", baseline="main"))
```

`EvalOps` is the blocking version with the same methods.

- **Idempotency.** `POST /experiments` needs an `Idempotency-Key` (8 to 128 characters). The same key
  with the same body returns the same experiment; the same key with a different body gets 409. A
  commit SHA is a good key: a retried CI job never starts a second experiment.
- **Experiments** take `max_concurrency` (1–64, default 4), `max_attempts` for safe retries
  (1–5, default 2) and an optional `judge_budget_tokens`.
- **Results.** `GET /experiments/{id}/results` returns the result set; `GET
  /experiments/{id}/runs/{run_id}/results` returns one case's stored results with their ids, for reviews.
- **Reports.** `GET /experiments/{id}/report?format=markdown|html|json|csv&baseline=<name>`.
  Reports are built from stored results only.
- **Baselines.** `POST /baselines` with a name and an experiment sets the active baseline of that name.
- **Prices.** `PUT /prices` records a model's input and output price per million tokens.

## Routes

| Area | Routes |
|---|---|
| Identity | `GET /me` |
| Projects | `/projects`, `/projects/{id}/members`, `/projects/{id}/api-keys` |
| Datasets | `/datasets`, `/datasets/{id}/versions`, `.../versions/import`, `/datasets/versions/{id}/export`, `.../purge` |
| Catalog | `GET /evaluators`, `/integrations`, `/judges`, `/judges/{id}/calibrations`, `/suites` |
| Experiments | `/experiments`, `.../{id}`, `.../cancel`, `.../runs`, `.../runs/{run_id}/results`, `.../results`, `.../compare`, `.../report` |
| Quality | `/baselines`, `/quality-gates`, `.../{id}/evaluate`, `/gate-evaluations/{id}`, `/results/{id}/reviews` |
| Traces | `/traces`, `/otlp/v1/traces`, `/traces/{id}` |
| Audit | `GET /audit-events` |

Project routes are under `/projects/{project_id}`.
