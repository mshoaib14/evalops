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

Modules are created when a milestone needs them, not ahead of time.

```text
evalops/
  apps/
    api/                    uvicorn entry point
    worker/                 worker entry point
  src/evalops/
    core/                   settings, errors, logging, constants
    domain/                 models and state machines, no I/O
      datasets/  experiments/  evaluation/  traces/  gates/  projects/
    evaluation/
      engine/               runs evaluators on one case
      metrics/
        deterministic/  rag/  agent/  security/
      judges/               judge protocol, prompts, verdict parsing
      calibration/          agreement statistics
      comparison/           baselines, paired statistics
      gates/                rule evaluation
    adapters/
      applications/         http, python callable
      tracing/              otlp mapping, trace submission
      mcp/                  MCP Integration Hub executions
      frameworks/           langchain, llamaindex (extras)
      evaluators/           ragas, deepeval (extras)
    providers/              anthropic, openai-compatible (extras)
    application/            services that combine the above
    infrastructure/
      database/             models, sessions, repositories, leases
      telemetry/
    security/               tokens, api keys, redaction, egress checks
    api/                    routes, schemas, errors
    reports/                renderers
    sdk/                    typed client
    cli/                    typer commands
  migrations/
  tests/
    unit/  integration/  contract/  security/  e2e/  fixtures/
  examples/
    rag-regression/  mcp-agent/  github-actions/
  docs/
```

Changes from the specification's tree: `integrations/llm_providers` becomes `providers/`;
`integrations/external_evaluators` moves under `adapters/evaluators/`, so there is one home for
"code that talks to someone else's library"; `infrastructure/queue` and `storage` are dropped
(leases live with the database, reports are rows plus rendered files); `domain/organizations` and
`baselines` fold into `projects` and `experiments`, where their invariants are enforced.
