"""Saturation curves with only two parameters, both easy to explain.

``kappa`` is the spend at which half of the maximum effect is reached and ``beta`` that
maximum. Neither curve has a slow start: the first euro is always the most productive.
"""

from typing import Any

import numpy as np
import pytensor.xtensor as ptx
from pymc_extras.prior import Prior
from pymc_marketing.mmm import SaturationTransformation
from pymc_marketing.serialization import serialization

from mmm.features.transforms import Array

# Makes the logistic curve worth exactly one half at kappa.
HALF = float(np.log(3) / 2)

_DEFAULTS = {
    "kappa": Prior("HalfNormal", sigma=1.0),
    "beta": Prior("HalfNormal", sigma=1.0),
}


@serialization.register
class ConcaveHill(SaturationTransformation):  # type: ignore[misc]
    """Hill curve with slope one."""

    default_priors = _DEFAULTS

    def function(self, x: Any, kappa: Any, beta: Any, *, dim: str | None = None) -> Any:
        """Evaluate the curve in the engine."""
        return beta * x / (x + kappa)


@serialization.register
class HalfLogistic(SaturationTransformation):  # type: ignore[misc]
    """Logistic curve, which reaches its ceiling sooner than Hill."""

    default_priors = _DEFAULTS

    def function(self, x: Any, kappa: Any, beta: Any, *, dim: str | None = None) -> Any:
        """Evaluate the curve in the engine."""
        return beta * ptx.math.tanh(HALF * x / kappa)


def saturate(kind: str, x: Array, kappa: Array, slope: Array) -> Array:
    """Share of the maximum effect reached, in NumPy. ``slope`` only affects Hill."""
    if kind == "logistic":
        return np.asarray(np.tanh(HALF * x / kappa), dtype=float)
    powered = x**slope
    return np.asarray(powered / (powered + kappa**slope), dtype=float)
