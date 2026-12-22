# Architecture overview

EvalOps answers one question for teams shipping LLM, RAG and agent systems: did this change make
the system better, and did it quietly break anything? It runs versioned datasets against an
application, scores every case with versioned evaluators, compares the result with an accepted
baseline, and returns a gate decision that CI can act on.

It evaluates systems; it does not host them. The application, its vector store and its agent
framework stay where they are, and EvalOps reaches them through adapters.

## Components

```mermaid
flowchart TB
    subgraph clients[Clients]
        cli[CLI]
        sdk[Python SDK]
        ci[GitHub Action]
    end

    subgraph evalops[EvalOps]
        api[API]
        worker[Worker]
        subgraph core[Core package]
            datasets[Datasets and suites]
            engine[Evaluation engine]
            metrics[Evaluators]
            judges[Judges and calibration]
            comparison[Baselines and comparison]
            gates[Quality gates]
            reports[Reports]
            traces[Trace model]
        end
        db[(PostgreSQL)]
    end

    subgraph external[Outside EvalOps]
        app[Application under test]
        providers[Judge providers]
        otel[OTLP sources: Langfuse, Phoenix, hub]
        hub[MCP Integration Hub, optional]
    end

    cli --> api
    sdk --> api
    ci --> cli
    api --> core
    worker --> core
    core --> db
    worker -->|adapters| app
    worker --> providers
    otel -->|OTLP| api
    worker -->|executions API| hub
```

| Component | Responsibility |
|---|---|
| API | Projects, datasets, suites, experiments, baselines, gates, traces, reports. Validates input, checks access, enqueues work. Never runs evaluations itself. |
| Worker | Claims case runs, calls the application through its adapter, runs evaluators and judges, stores results. Any number of workers. |
| Datasets and suites | Content-addressed, immutable dataset versions; suites that pin a version or follow `latest`. |
| Evaluation engine | Runs a suite's evaluators on one case output; isolates evaluator failures from each other. |
| Evaluators | Built-in deterministic, RAG, agent and security metrics; model-based metrics through judges; external frameworks through adapters. |
| Judges and calibration | Versioned judge configurations, structured verdicts, agreement with human labels. |
| Baselines and comparison | Compatibility checks, paired per-case differences, bootstrap intervals. |
| Quality gates | Rules over metrics and baseline deltas; `PASSED`, `FAILED`, `INCONCLUSIVE` or `ERROR`. |
| Reports | JSON, CSV, Markdown and HTML, built from stored results only. |
| Trace model | One canonical span tree, mapped from OTLP, the hub's executions and direct submissions. |

Everything except the API's HTTP layer and the worker loop is plain Python with no FastAPI or
database imports, which is what makes the [local mode](../adr/012-local-mode.md) possible: the same
engine runs in a developer's process against a JSONL file.

## Documents

- [System context](system-context.md): actors, external systems, trust boundaries.
- [Domain model](domain-model.md): entities, invariants and tables.
- [Evaluation engine](evaluation-engine.md): evaluator contract, metric families, judges, calibration, statistics.
- [Experiment lifecycle](experiment-lifecycle.md): states, leases, retries, cancellation, idempotency.
- [Technology validation](technology-validation.md): measured dependency decisions.
- [Specification review](spec-review.md): conflicts, gaps, risks and corrections.
- [Threat model](../security/threat-model.md).
- [ADRs](../adr/README.md) and the [milestone plan](../plan/milestones.md).

## Repository structure

```text
evalops/
  apps/
    api/  worker/           process entry points
  src/evalops/
    core/                   settings, errors, logging, constants, redaction, state machine
    domain/                 datasets, experiments, evaluation, traces, gates, access (no I/O)
    evaluation/
      engine/               evaluator contract, registry, runner
      metrics/              general, rag, agent, security, performance, model-based
      judges/               providers, prompts, rubrics, verdict parsing, budgets
      calibration.py  statistics.py  compare.py  gating.py  results.py  execution.py
    adapters/               http, python callable, recorded outputs, retrievers, traced apps
    integrations/           Ragas and DeepEval metrics as evaluators (local runs)
    traces/                 OTLP mapping, MCP hub executions
    application/            services: catalog, datasets, experiments, quality, traces, bootstrap
    infrastructure/database models and sessions
    security/               tokens, API keys, scopes, egress guard
    worker/                 claim loop, run processor, budgets
    api/                    routes, views, middleware, errors
    reporting/              JSON, CSV, Markdown and HTML renderers
    local/                  suite files and the in-process runner
    sdk/                    typed HTTP client
    cli/                    typer commands
  migrations/               schema, row security, grants, claim and sweep functions
  scripts/                  database init, organization bootstrap, example runs
  tests/unit/  tests/integration/
  examples/
    rag_regression/  mcp_agent/  github-actions/
  docs/
```

Changes from the specification's tree: providers live with the judges that use them; outside
evaluation frameworks live in `integrations/`, so there is one home for code that wraps someone
else's library; there is no queue or storage module (leases live in the database, reports are
rendered from stored results); organizations and baselines fold into the services that enforce
their rules.
