"""Engine that finds it unlikely that advertising explains most of the sales."""

from typing import Any

import pandas as pd
import pymc.dims as pmd
from pymc_marketing.mmm import MMM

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
