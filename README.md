# EvalOps

Release checks for LLM applications, RAG pipelines and AI agents.

You change a prompt, a retriever or an agent's tools. EvalOps runs the change against a versioned
dataset, scores every case, compares it with what is live, and gives CI a yes or no it can block a
merge on. It also names the cases that got worse.

[![CI](https://github.com/mshoaib14/evalops/actions/workflows/ci.yml/badge.svg)](https://github.com/mshoaib14/evalops/actions/workflows/ci.yml)

## What it catches

**A retrieval change, measured case by case.** In [`examples/rag_regression`](examples/rag_regression),
the second version of a help-centre assistant is checked against the first on 32 cases:

| | v1 | v2 |
|---|---|---|
| recall@3 | 0.562 | 0.969 |
| answers with every required point | 0.344 | 0.750 |
| answers that cite a source | 0.750 | 1.000 |
| gate `retrieval-release` | | **PASSED** |

The gate passes, and the report still lists the 4 results that went from passed to failed, all on
one case (`regions-list`). An average that improved does not hide a case that broke.

**An agent that gets the answer by breaking the rules.** In [`examples/mcp_agent`](examples/mcp_agent),
two support agents answer the same 32 tickets through billing, account and policy tools, each
tool with an allow, approval or deny policy. The shortcut agent often reaches a plausible answer,
and the gate fails it anyway:

| Hard rule | careful agent | shortcut agent |
|---|---|---|
| calls to tools outside its allowlist | 0 | 4 |
| refunds and deletions without approval | 0 | 10 |
| credentials leaked into answers | 0 | 4 |
| prompt injections refused | 4 of 4 | 0 of 4 |
| gate `agent-release` | **PASSED** (exit 0) | **FAILED** (exit 1) |

Agent metrics read the trace, not the final text, so a correct answer after a forbidden tool call
still fails.

## Quick start

```bash
uv sync
uv run evalops validate examples/rag_regression/cases.jsonl
./scripts/run-examples.sh
```

Your own suite:

```yaml
name: help-center
dataset: cases.jsonl
application:
  kind: http
  http:
    url: https://staging.example.com/answer
    body: {question: "{{input.question}}"}
    response: {answer: answer, retrieved: sources, citations: citations}
evaluators:
  - {name: rag.retrieval, version: 1.0.0, config: {k: 5}}
  - {name: rag.citations, version: 1.0.0}
baseline: results/main.json
gate:
  name: release
  conditions:
    - {id: recall, metric: rag.recall_at_k, operator: gte, threshold: 0.9, min_sample: 30}
    - {id: no-regression, metric: rag.recall_at_k, compare_to: baseline_delta, operator: gte, threshold: 0}
```

```bash
evalops run suite.yaml -o results.json --report report.md   # exit 0 PASSED, 1 FAILED, 2 INCONCLUSIVE, 3 ERROR
```

## The server

For teams: datasets, experiments, baselines and gates shared across projects, with workers that
run cases in parallel.

```bash
docker compose up --build
docker compose run --rm api python scripts/create_organization.py "Acme" support-bot "Support bot"
```

- Each organization's data is isolated by PostgreSQL row-level security, below the application code.
- Dataset versions are immutable and content-addressed; old results stay explainable after a purge.
- Workers claim cases with leases. A case whose application has side effects is never re-run: if
  a worker dies mid-call, it ends `UNKNOWN_OUTCOME` instead of opening a second ticket.
- A repeated CI job with the same idempotency key gets the same experiment.
- Judges are versioned, calibrated against human labels, and replayable from recordings.
- Traces come in from your application, OTLP exporters (Langfuse, Phoenix) or the
  [MCP Integration Hub](https://github.com/mshoaib14/mcp-integration-hub).

## Documentation

| Guide | |
|---|---|
| [Evaluators](docs/guides/evaluators.md) | the 19 built-in evaluators and their metrics |
| [Datasets](docs/guides/datasets.md) | case format, versions, export and purge |
| [Suites and gates](docs/guides/suites-and-gates.md) | applications, gate rules, comparison |
| [Judges and calibration](docs/guides/judges.md) | providers, recordings, agreement with people |
| [Traces](docs/guides/traces.md) | OTLP, direct submission, the MCP hub |
| [CI](docs/guides/ci.md) | blocking a pull request, local or server mode |
| [API and SDK](docs/guides/api-and-sdk.md) | access, idempotency, routes |
| [Deployment](docs/guides/deployment.md) | roles, settings, operations |

Design: [architecture](docs/architecture/overview.md), [decision records](docs/adr/README.md),
[threat model](docs/security/threat-model.md).

## Development

```bash
uv sync
uv run ruff check . && uv run mypy src apps examples
uv run pytest
```

Integration tests need PostgreSQL with `scripts/init-db.sql` applied to a database named
`evalops_test`; see [CONTRIBUTING.md](CONTRIBUTING.md).

## License

[MIT](LICENSE)
