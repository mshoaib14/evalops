"""Descriptive statistics, seeded bootstrap intervals and agreement measures, in plain Python.

Every function is checked against SciPy in the test suite.
"""

import math
import random
import statistics
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal

from evalops.core.constants import STATISTICS


@dataclass(frozen=True)
class Summary:
    count: int
    mean: float | None
    median: float | None
    stdev: float | None
    p95: float | None
    minimum: float | None
    maximum: float | None


@dataclass(frozen=True)
class Interval:
    low: float
    high: float
    level: float


def percentile(values: Sequence[float], q: float) -> float:
    """Linear interpolation between closest ranks (the default in NumPy)."""
    if not values:
        raise ValueError("percentile of no values")
    ordered = sorted(values)
    position = (len(ordered) - 1) * q / 100
    lower = math.floor(position)
    upper = min(lower + 1, len(ordered) - 1)
    return ordered[lower] + (ordered[upper] - ordered[lower]) * (position - lower)


def summarize(values: Sequence[float]) -> Summary:
    if not values:
        return Summary(0, None, None, None, None, None, None)
    return Summary(
        count=len(values),
        mean=statistics.fmean(values),
        median=statistics.median(values),
        stdev=statistics.stdev(values) if len(values) > 1 else None,
        p95=percentile(values, 95),
        minimum=min(values),
        maximum=max(values),
    )


def _interval(estimates: list[float], level: float) -> Interval:
    tail = (1 - level) / 2 * 100
    return Interval(percentile(estimates, tail), percentile(estimates, 100 - tail), level)


def bootstrap_mean(
    values: Sequence[float],
    *,
    resamples: int = STATISTICS.bootstrap_resamples,
    level: float = STATISTICS.confidence_level,
    seed: int = STATISTICS.seed,
) -> Interval | None:
    """Percentile bootstrap interval for the mean. None below the minimum sample: too few cases to say."""
    if len(values) < STATISTICS.min_sample_for_interval:
        return None
    rng = random.Random(seed)  # noqa: S311 - reproducible resampling, not security
    size = len(values)
    estimates = [statistics.fmean(rng.choices(values, k=size)) for _ in range(resamples)]
    return _interval(estimates, level)


def paired_bootstrap_delta(
    current: Sequence[float],
    baseline: Sequence[float],
    *,
    resamples: int = STATISTICS.bootstrap_resamples,
    level: float = STATISTICS.confidence_level,
    seed: int = STATISTICS.seed,
) -> Interval | None:
    """Interval for mean(current - baseline) over the same cases, resampling case pairs together."""
    if len(current) != len(baseline):
        raise ValueError("paired samples must have the same length")
    differences = [after - before for after, before in zip(current, baseline, strict=True)]
    return bootstrap_mean(differences, resamples=resamples, level=level, seed=seed)


def cohen_kappa(first: Sequence[str], second: Sequence[str]) -> float:
    """Agreement between two raters on categories, corrected for chance."""
    if len(first) != len(second) or not first:
        raise ValueError("kappa needs two equally long, non-empty label lists")
    total = len(first)
    observed = sum(a == b for a, b in zip(first, second, strict=True)) / total
    counts_first, counts_second = Counter(first), Counter(second)
    expected = sum(counts_first[label] * counts_second[label] for label in counts_first) / total**2
    if expected == 1:
        return 1.0
    return (observed - expected) / (1 - expected)


def weighted_kappa(
    first: Sequence[int],
    second: Sequence[int],
    *,
    categories: int,
    weights: Literal["linear", "quadratic"] = "quadratic",
) -> float:
    """Kappa for ordinal ratings 0..categories-1, where near misses count as partial agreement."""
    if len(first) != len(second) or not first:
        raise ValueError("kappa needs two equally long, non-empty rating lists")
    power = 1 if weights == "linear" else 2
    span = (categories - 1) ** power or 1
    total = len(first)
    counts_first, counts_second = Counter(first), Counter(second)
    observed = sum(abs(a - b) ** power for a, b in zip(first, second, strict=True)) / (span * total)
    expected = sum(
        counts_first[i] * counts_second[j] * abs(i - j) ** power for i in counts_first for j in counts_second
    ) / (span * total**2)
    if expected == 0:
        return 1.0
    return 1 - observed / expected


def _ranks(values: Sequence[float]) -> list[float]:
    order = sorted(range(len(values)), key=lambda index: values[index])
    ranks = [0.0] * len(values)
    start = 0
    while start < len(order):
        end = start
        while end + 1 < len(order) and values[order[end + 1]] == values[order[start]]:
            end += 1
        for position in range(start, end + 1):
            ranks[order[position]] = (start + end) / 2 + 1
        start = end + 1
    return ranks


def spearman(first: Sequence[float], second: Sequence[float]) -> float | None:
    """Rank correlation with ties averaged. None when either side is constant."""
    if len(first) != len(second) or len(first) < 2:
        raise ValueError("correlation needs two equally long lists of at least two values")
    left, right = _ranks(first), _ranks(second)
    if len(set(left)) == 1 or len(set(right)) == 1:
        return None
    return statistics.correlation(left, right)
