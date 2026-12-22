# ADR-008: One canonical span tree, mapped from OTLP and the MCP hub

- **Status:** Proposed
- **Date:** 2026-12-22

## Context

Agent and RAG metrics read the trace. Sources disagree on attribute names: OpenTelemetry GenAI
conventions (`gen_ai.*`), OpenInference (Phoenix), Langfuse, and the hub's own fields.

## Options

1. Store raw spans and let each metric parse them. Every metric re-implements mapping.
2. Map every source into one span model at ingestion, keep the raw attributes alongside.

## Decision

Option 2. A span has kind (`agent`, `llm`, `retrieval`, `tool`, `other`), timing, model, tokens,
cost, tool fields, retrieval fields, status and error. Mappers per source are small, tested
tables. Unknown spans become `other` rather than being dropped.

## Consequences

Metrics depend on one model. Adding a source is one mapper and its fixtures.

## Security and operations

Ingestion is size-limited and redacted before storage. Raw attributes are subject to the same redaction.
