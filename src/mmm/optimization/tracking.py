"""What happened after a plan: whether it was followed and whether sales were as expected."""

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Literal

import numpy as np
import pandas as pd

from mmm.ingest.schema import DATE, SALES, SPEND, media_column
from mmm.models.base import interval
from mmm.models.pymc_marketing_model import PyMCMarketingMMM

State = Literal["sin datos", "pocas semanas", "no seguido", "esperado", "menos", "más"]
# A channel follows the plan if its spend is this close.
CLOSE = 0.15
# Weeks before looking at whether sales responded.
ENOUGH = 4


@dataclass(frozen=True)
class Progress:
    """A plan against what really happened.

    Attributes:
        state: Summary of the comparison.
        dates: Periods since the plan started.
        spend: Real spend of each channel in those periods.
        sales: Real sales.
        expected: Lowest, highest and best estimate of the sales that the model expected in each
            period with the real spend.
        total: The same range for all the periods together.
        away: Channels whose spend was not the planned one.
        effect: Range of the sales per period that the real change of spend would bring.
        visible: Whether such an effect would stand out from the usual ups and downs.
    """

    state: State
    dates: list[pd.Timestamp]
    spend: pd.DataFrame
    sales: list[float]
    expected: list[tuple[float, float, float]]
    total: tuple[float, float, float] | None
    away: list[str]
    effect: tuple[float, float, float] | None
    visible: bool


def _last(mid: float, low: float, high: float) -> tuple[float, float, float]:
    """Ends first and then the best estimate, as the page wants them."""
    return low, high, mid


def progress(
    model: PyMCMarketingMMM,
    table: pd.DataFrame,
    last: pd.Timestamp,
    start: pd.Timestamp,
    plan: Mapping[str, float],
    usual: Mapping[str, float],
) -> Progress:
    """Compare a plan with the data that arrived later.

    Args:
        model: Model used to decide.
        table: Newest canonical table of the client.
        last: Last period that the model saw.
        start: First day of the plan.
        plan: Decided spend per period of each channel.
        usual: Spend per period of each channel before deciding.
    """
    names = model.channels
    later = table[pd.to_datetime(table[DATE]) > last].reset_index(drop=True)
    inside = (pd.to_datetime(later[DATE]) >= start).to_numpy()
    spend = later.loc[inside, [media_column(name, SPEND) for name in names]].astype(float)
    spend.columns = pd.Index(names)
    if not inside.any():
        return Progress("sin datos", [], spend, [], [], None, [], None, False)
    real = later.loc[inside, SALES].to_numpy(dtype=float)
    draws = model.predictive_draws(later)[:, inside]
    each = [_last(*interval(column)) for column in draws.T]
    sold, low, high = interval(draws.sum(axis=1))
    mean = spend.mean()
    away = [
        name
        for name in names
        if abs(mean[name] - plan[name]) > CLOSE * max(plan[name], usual[name])
    ]
    both = np.stack([mean.to_numpy(), np.array([usual[name] for name in names])])
    steady = model.steady_draws(both).sum(axis=2)
    middle, least, most = interval(steady[:, 0] - steady[:, 1])
    state: State = "esperado"
    if len(real) < ENOUGH:
        state = "pocas semanas"
    elif away:
        state = "no seguido"
    elif real.sum() < low:
        state = "menos"
    elif real.sum() > high:
        state = "más"
    return Progress(
        state,
        list(pd.to_datetime(later.loc[inside, DATE])),
        spend.reset_index(drop=True),
        real.tolist(),
        each,
        (low, high, sold),
        away,
        (least, most, middle),
        abs(middle) * len(real) > (high - low) / 2,
    )
