import numpy as np
import pytest
from scipy import stats

from evalops.evaluation.statistics import (
    bootstrap_mean,
    cohen_kappa,
    paired_bootstrap_delta,
    percentile,
    spearman,
    weighted_kappa,
)

RNG = np.random.default_rng(7)


@pytest.mark.parametrize("q", [0, 5, 50, 95, 100])
def test_percentile_matches_numpy(q: float) -> None:
    values = RNG.normal(size=37).tolist()
    assert percentile(values, q) == pytest.approx(float(np.percentile(values, q)))


def test_cohen_kappa_textbook_example() -> None:
    # 50 items: both yes 20, yes/no 5, no/yes 10, both no 15. Kappa is 0.4.
    first = ["yes"] * 25 + ["no"] * 25
    second = ["yes"] * 20 + ["no"] * 5 + ["yes"] * 10 + ["no"] * 15
    assert cohen_kappa(first, second) == pytest.approx(0.4)


def matrix_weighted_kappa(first: list[int], second: list[int], categories: int, power: int) -> float:
    observed = np.zeros((categories, categories))
    for a, b in zip(first, second, strict=True):
        observed[a, b] += 1
    expected = np.outer(observed.sum(axis=1), observed.sum(axis=0)) / observed.sum()
    grid = np.arange(categories)
    weights = np.abs(grid[:, None] - grid[None, :]) ** power
    return float(1 - (weights * observed).sum() / (weights * expected).sum())


@pytest.mark.parametrize(("weights", "power"), [("linear", 1), ("quadratic", 2)])
def test_weighted_kappa_matches_the_matrix_form(weights: str, power: int) -> None:
    first = RNG.integers(0, 5, size=60).tolist()
    second = [min(4, max(0, value + int(RNG.integers(-1, 2)))) for value in first]
    expected = matrix_weighted_kappa(first, second, 5, power)
    assert weighted_kappa(first, second, categories=5, weights=weights) == pytest.approx(expected)  # type: ignore[arg-type]


def test_spearman_matches_scipy_with_ties() -> None:
    first = [1, 2, 2, 3, 4, 4, 4, 5, 6, 7]
    second = [2, 1, 3, 3, 5, 4, 6, 6, 8, 7]
    assert spearman(first, second) == pytest.approx(stats.spearmanr(first, second).statistic)


def test_spearman_of_a_constant_side_is_undefined() -> None:
    assert spearman([1, 1, 1], [1, 2, 3]) is None


def test_bootstrap_is_reproducible_and_brackets_the_mean() -> None:
    values = RNG.uniform(size=40).tolist()
    first, second = bootstrap_mean(values), bootstrap_mean(values)
    assert first == second
    assert first is not None
    assert first.low < float(np.mean(values)) < first.high


def test_no_interval_below_the_minimum_sample() -> None:
    assert bootstrap_mean([0.1] * 29) is None


def test_paired_delta_needs_equal_lengths() -> None:
    with pytest.raises(ValueError, match="same length"):
        paired_bootstrap_delta([1.0, 2.0], [1.0])
    interval = paired_bootstrap_delta([1.0] * 30, [0.5] * 30)
    assert interval is not None
    assert interval.low == pytest.approx(0.5)
