"""Engine that finds it unlikely that advertising explains most of the sales."""

from typing import Any

import numpy as np
import pandas as pd
import pymc.dims as pmd
from pymc_marketing.mmm import MMM
from pytensor.xtensor import as_xtensor

from mmm.features.transforms import Array

# How fast the penalty grows: 0.05 means that ten points over the limit weigh two sigmas.
TOLERANCE = 0.05
MAX_MEDIA_SHARE = 0.5


class CappedMMM(MMM):  # type: ignore[misc]
    """The usual engine plus a penalty when media goes over half of all sales."""

    def build_model(self, X: Any, y: pd.Series | None = None, **kwargs: Any) -> None:
        """Build the usual model and add the penalty. When loading, ``y`` comes inside ``X``."""
        super().build_model(X, y, **kwargs)
        sales = self.model["target_data"].get_value()
        with self.model:
            share = self.model["channel_contribution"].sum() / float(sales.sum() / sales.max())
            excess = pmd.math.maximum(share - MAX_MEDIA_SHARE, 0)
            # An observation, since the engine cannot differentiate a plain potential here.
            pmd.Normal("media_cap", mu=excess, sigma=TOLERANCE, observed=0.0)


def add_total_measure(
    engine: Any, name: str, before: Array, after: Array, change: float, error: float
) -> None:
    """Tell the engine how much all the channels sold together in a test.

    Args:
        engine: Built model.
        name: Name of the observation.
        before: Spend of each channel, as a share of its maximum.
        after: The same during the test.
        change: Difference in sales, as a share of the best period.
        error: Its error.
    """
    parameters = {
        parameter: engine.model[variable]
        for parameter, variable in engine.saturation.variable_mapping.items()
    }

    def sold(spend: Array) -> Any:
        # The derivative of the curve does not exist at exactly zero.
        x = as_xtensor(np.maximum(spend, 1e-9), dims=("channel",))
        return engine.saturation.function(x, **parameters).sum()

    with engine.model:
        pmd.Normal(name, mu=sold(after) - sold(before), sigma=error, observed=change)
