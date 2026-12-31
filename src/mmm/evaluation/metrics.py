"""Error measures of a prediction."""

import numpy as np

from mmm.features.transforms import Array


def mape(actual: Array, predicted: Array) -> float:
    """Mean of the relative errors, ignoring periods without sales."""
    sold = actual != 0
    return float(np.mean(np.abs((actual[sold] - predicted[sold]) / actual[sold])))


def wmape(actual: Array, predicted: Array) -> float:
    """Total absolute error over total sales, so that big weeks weigh more."""
    return float(np.abs(actual - predicted).sum() / np.abs(actual).sum())


def r2(actual: Array, predicted: Array) -> float:
    """Share of the variation explained. Negative if a flat line would do better."""
    spread = ((actual - actual.mean()) ** 2).sum()
    return float(1 - ((actual - predicted) ** 2).sum() / spread) if spread > 0 else float("nan")
