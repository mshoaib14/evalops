# Technology validation

Versions, licences and core dependency counts read from PyPI on 22 Dec 2026. Core dependencies are
the ones installed without extras. Adapter APIs were read from the published wheels, not from tutorials.

## Core platform

| Package | Version | Licence | Core deps | Use |
|---|---|---|---|---|
| fastapi | 0.168.4 | MIT | 7 | API |
| pydantic | 2.14.4 | MIT | 4 | Models at every boundary |
| sqlalchemy | 2.1.10 | MIT | 1 | ORM, async sessions |
| alembic | 1.20.1 | MIT | 4 | Migrations |
| asyncpg | 0.32.0 | Apache-2.0 | 1 | PostgreSQL driver |
| typer | 0.29.5 | MIT | 5 | CLI |
| httpx | 0.29.0 | BSD-3-Clause | 4 | HTTP adapter, SDK, providers |
| jsonschema | 4.26.0 | MIT | 4 | Structured output and argument checks |
| jinja2 | 3.1.6 | BSD | 1 | HTML and Markdown reports |
| opentelemetry-proto | 1.46.2 | Apache-2.0 | 1 | Decoding OTLP protobuf trace exports |
| openinference-semantic-conventions | 0.1.48 | Apache-2.0 | 0 | Attribute names when mapping Phoenix-style spans |

All support Python 3.12 and 3.13. The project targets 3.13, minimum 3.12.

## Background jobs

| Option | Facts | Fit |
|---|---|---|
| **PostgreSQL leases on the run rows** (`FOR UPDATE SKIP LOCKED`) | No new dependency. The case run row is already the unit of work and holds its status. | Chosen ([ADR-002](../adr/002-postgresql-job-leases.md)) |
| procrastinate 3.12.0 (MIT) | Requires `psycopg[pool]`, a second driver next to asyncpg. Job rows separate from run rows. | Two state machines to keep in step |
| arq 0.28.0 (MIT), taskiq 0.13.0 (MIT) | Need Redis or another broker | A second store whose loss loses queued work |

## Evaluation ecosystem

| Package | Version | Licence | Core deps | Finding | Decision |
|---|---|---|---|---|---|
| ragas | 0.4.4 | Apache-2.0 | 21 | Pulls `langchain`, `langchain-community`, `langchain_openai`, `datasets`, `instructor`. Metrics are classes on `Metric` / `SingleTurnMetric` / `MultiTurnMetric`; a newer `metrics/collections` package exists next to the older `_faithfulness`-style modules. | Optional extra `evalops[ragas]`, wrapped as external evaluators |
| deepeval | 4.3.7 | Apache-2.0 | 31 | Core deps include `pytest`, `posthog`, `grpcio`, `pyfiglet`. Metrics subclass `BaseMetric` with `measure(test_case: LLMTestCase)`. | Optional extra; telemetry opted out before import |
| trulens | 2.17.2 | MIT | 5 | Feedback functions | Later, if a user needs it |
| arize-phoenix | 23.2.0 | **Elastic-2.0** (not OSI open source) | 54 | Speaks OTLP with OpenInference attributes | Not imported. Interoperate through OTLP ingestion only |
| langfuse | 5.3.0 | MIT | 9 | v5 is built on OpenTelemetry (`opentelemetry-exporter-otlp-proto-http` is a core dep) | Ingest its traces through OTLP; export results through its API as an optional adapter |
| langchain-core | 1.9.6 | MIT | 12 | Retriever interface | Optional extra for the retrieval adapter |
| llama-index-core | 0.14.26 | MIT | 29 | Retriever interface | Optional extra |
| mcp | 2.4.0 | MIT | 18 | Not needed by the core | The MCP adapter reads hub executions over HTTP; no SDK dependency |

## Judge providers

| Package | Version | Licence | Use |
|---|---|---|---|
| anthropic | 2.24.0 | Apache-2.0 | Judge provider |
| openai | 3.74.1 | Apache-2.0 | Judge provider; also any OpenAI-compatible server (vLLM, Ollama) by base URL |

Provider clients sit behind one `JudgeProvider` protocol and are extras, so the core installs without them.

## Statistics

Bootstrap intervals, paired differences, Cohen's kappa (plain and weighted) and Spearman correlation
are a few dozen lines each. They are implemented in the package with a seeded random generator, so a
report is reproducible, and tested against `scipy` 1.18.1 (dev dependency only).

## PII detection

presidio-analyzer 2.2.366 (MIT) needs a spaCy model download. The first release ships pattern-based
redaction (emails, phone numbers, keys, tokens) in the core. **Decision D6.**

As built: the Presidio extra is not shipped. Pattern redaction covers secrets and contact details;
names and addresses are not detected. See the threat model's decisions that carry risk.
