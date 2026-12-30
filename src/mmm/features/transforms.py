"""Reference NumPy versions of the media transformations.

They generate synthetic data and check the engine's own implementation.
"""

import numpy as np
from numpy.typing import NDArray

Array = NDArray[np.float64]


def geometric_weights(alpha: float, l_max: int) -> Array:
    """Weights that decay by a constant factor and sum to one."""
    weights = np.power(float(alpha), np.arange(l_max))
    return np.asarray(weights / weights.sum(), dtype=float)


def weibull_weights(lam: float, k: float, l_max: int) -> Array:
    """Weibull density over the window, scaled to 0-1 and then to sum one."""
    if l_max == 1:
        return np.ones(1)
    log_t = np.log(np.arange(1, l_max + 1)) - np.log(lam)
    # Logarithms keep the shape when every density is too small to represent.
    log_density = (k - 1) * log_t - np.exp(np.minimum(k * log_t, 700.0))
    density = np.exp(log_density - log_density.max())
    scaled = (density - density.min()) / (1 - density.min())
    return np.asarray(scaled / scaled.sum(), dtype=float)


def adstock(x: Array, weights: Array) -> Array:
    """Spread each value over the following periods; earlier spend counts as zero."""
    return np.asarray(np.convolve(x, weights)[: len(x)], dtype=float)


def hill(x: Array, kappa: float, slope: float) -> Array:
    """Saturation curve: 0 with no spend, 0.5 at ``kappa``, tending to 1."""
    powered = np.power(x, slope)
    return np.asarray(powered / (powered + kappa**slope), dtype=float)
