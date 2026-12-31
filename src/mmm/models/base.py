"""Interface that every model must offer, so the rest of the tool ignores the engine."""

from abc import ABC, abstractmethod
from pathlib import Path
from typing import Self

import numpy as np
import pandas as pd
from numpy.typing import NDArray

Array = NDArray[np.float64]
LEVEL = 0.9


def interval(draws: Array, level: float = LEVEL) -> tuple[float, float, float]:
    """Mean and central credible interval of a set of draws."""
    tail = (1 - level) / 2
    low, high = np.quantile(draws, [tail, 1 - tail])
    return float(draws.mean()), float(low), float(high)


class BaseMMM(ABC):
    """A Marketing Mix Model. Money is always in the client's currency."""

    @abstractmethod
    def fit(self, table: pd.DataFrame) -> Self:
        """Estimate the model from a canonical table."""

    @abstractmethod
    def predict(self, future: pd.DataFrame, level: float = LEVEL) -> pd.DataFrame:
        """Predict sales for the periods right after training."""

    @abstractmethod
    def fitted_values(self, level: float = LEVEL) -> pd.DataFrame:
        """Sales that the model would have expected in each training period."""

    @abstractmethod
    def sampling_quality(self) -> dict[str, float]:
        """Worst ``rhat`` and ``ess`` of the parameters, and number of ``divergences``."""

    @abstractmethod
    def control_draws(self) -> dict[str, Array]:
        """Draws of the sales per period at the highest value of each non-media variable."""

    @abstractmethod
    def control_effects(self, level: float = LEVEL) -> pd.DataFrame:
        """Sales per period at the highest value of each non-media variable."""

    @abstractmethod
    def roas_draws(self, increase: float = 0.01) -> tuple[Array, Array]:
        """Draws of average and marginal ROAS, with one column per channel."""

    @abstractmethod
    def media_draws(self, spend: pd.DataFrame | None = None) -> Array:
        """Sales caused by each channel under a spend plan.

        Args:
            spend: One column per channel. The training spend if omitted. Spend before
                its first row counts as zero.

        Returns:
            Array of draws, periods and channels.
        """

    @abstractmethod
    def steady_draws(self, spend: Array) -> Array:
        """Sales per period of each channel if its spend stays constant.

        Args:
            spend: Money per period, with one row per plan and one column per channel.

        Returns:
            Array of draws, plans and channels.
        """

    @abstractmethod
    def training_spend(self) -> pd.DataFrame:
        """Spend per period seen in training, with one column per channel."""

    @abstractmethod
    def contributions(self, level: float = LEVEL) -> pd.DataFrame:
        """Sales attributed to each channel and to the baseline in training."""

    @abstractmethod
    def roas(self, level: float = LEVEL) -> pd.DataFrame:
        """Average ROAS and ROAS of an extra 1 % of spend, by channel."""

    @abstractmethod
    def response_curves(
        self, multipliers: Array | None = None, level: float = LEVEL
    ) -> pd.DataFrame:
        """Sales per period as constant spend varies, by channel."""

    @abstractmethod
    def save(self, folder: Path) -> None:
        """Write the fitted model to a folder."""

    @classmethod
    @abstractmethod
    def load(cls, folder: Path) -> Self:
        """Read a model written by ``save``."""
