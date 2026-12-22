# ADR-006: Judges as versioned configurations with calibration tracked separately

- **Status:** Accepted
- **Date:** 2026-12-22

## Context

Model-based scores vary by model, prompt and rubric, and a judge's own confidence is not
agreement with people (spec §11).

## Options

1. Judge prompts in code, model from settings. Simple; past results cannot be explained after a change.
2. Judge configuration as an immutable record referenced by every result, with calibration
   computed per judge version and rubric.

## Decision

Option 2. Structured output validated against a JSON Schema, one repair attempt, then `error`.
Calibration status (`uncalibrated`, `calibrated`, `poor`) comes from agreement with human labels
on a calibration set; gates can require it.

## Consequences

Reports show the judge version and calibration status next to every model-based metric.
Changing a prompt or model resets calibration to `uncalibrated` for that new version.

## Security and operations

Untrusted content goes into delimited blocks. Spend is bounded per experiment. Provider keys live
in the worker's secret store.
