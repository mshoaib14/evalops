# ADR-003: EvalOps' own evaluation model; outside frameworks as optional adapters

- **Status:** Proposed
- **Date:** 2026-12-22

## Context

Ragas, DeepEval, TruLens, Phoenix and Langfuse each have their own case and metric model.
Measured on 22 Dec 2026: ragas 0.4.4 pulls langchain and datasets; deepeval 4.3.7 pulls pytest and
posthog; arize-phoenix 23.2.0 is Elastic-2.0.

## Options

1. Build on one framework's model. Fast start; its breaking changes become ours, and its
   dependencies become the core's.
2. Own canonical model (cases, outputs, traces, results); frameworks wrapped as evaluators or
   trace sources.

## Decision

Option 2. Core models are Pydantic in `domain/`. `adapters/evaluators/ragas` and `/deepeval` wrap
selected metrics as `model` evaluators and are installed as extras. Phoenix and Langfuse
interoperate through OTLP only; Phoenix code is never imported.

## Consequences

The core installs with a short dependency list. Adapter metrics carry the framework name and
version in their provenance, so a framework upgrade shows up as a new evaluator version.

## Security and operations

Adapters import lazily and run with the framework's telemetry disabled. Each adapter has contract
tests pinned to its supported version range.
