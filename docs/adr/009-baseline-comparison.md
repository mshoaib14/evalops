# ADR-009: Baselines with explicit compatibility and paired statistics

- **Status:** Accepted
- **Date:** 2026-12-22

## Context

A regression report is only useful if the two experiments are comparable and the uncertainty is visible.

## Options

1. Compare aggregates only. Simple; hides which cases moved and ignores pairing.
2. Paired per-case comparison with compatibility checks and bootstrap intervals above a minimum sample.

## Decision

Option 2. Compatible = same dataset version (or matched `case_key`s with a warning) and the same
evaluator version per metric. Incompatible comparisons are refused with the reason, or run with
`--allow-incompatible`, which marks the report. Intervals are seeded for reproducibility.

## Consequences

Every number is shown with `n`. Small samples say "too few cases" instead of an interval.

## Security and operations

Setting a baseline needs the project administrator role and is audited.
