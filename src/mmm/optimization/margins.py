"""What advertising earns once products are paid for, week by week."""

from dataclasses import dataclass

import numpy as np
import pandas as pd

from mmm.features.transforms import Array
from mmm.ingest.schema import COSTED, DATE, GROSS_PROFIT, SALES
from mmm.models.base import LEVEL, BaseMMM, interval

# Part of the sales whose cost must be known to trust the margin.
MIN_COSTED = 0.8
RECENT_DAYS = 365


@dataclass(frozen=True)
class ObservedMargin:
    """Gross margin of the shop, before shipping, payment fees and advertising.

    Attributes:
        margin: Gross profit for each unit of sales, in the last year with data.
        covered: Part of the sales whose product cost is known.
        reliable: Whether that is enough to use the margin.
        by_period: Margin of each period of the table; the usual one where it is unknown.
    """

    margin: float
    covered: float
    reliable: bool
    by_period: Array


def observed_margin(table: pd.DataFrame) -> ObservedMargin | None:
    """Gross margin from the shop's own costs. None if there are none."""
    if GROSS_PROFIT not in table or COSTED not in table:
        return None
    known = table[GROSS_PROFIT].notna() & (table[COSTED] > 0)
    recent = known & (table[DATE] > table[DATE].max() - pd.Timedelta(days=RECENT_DAYS))
    if not recent.any():
        return None
    rows = table[recent]
    margin = float(rows[GROSS_PROFIT].sum() / rows[COSTED].sum())
    covered = float(rows[COSTED].sum() / rows[SALES].sum())
    ratio = (table[GROSS_PROFIT] / table[COSTED]).where(known, margin)
    return ObservedMargin(
        margin=margin,
        covered=min(covered, 1.0),
        reliable=covered >= MIN_COSTED and 0 < margin <= 1,
        by_period=ratio.to_numpy(dtype=float),
    )


def channel_profit(model: BaseMMM, margin: float | Array, level: float = LEVEL) -> pd.DataFrame:
    """What each channel left in the whole period after paying products and ads.

    Args:
        model: Fitted model.
        margin: Share of each sale left before advertising, the same always or by period.
        level: Probability inside the ranges.

    Returns:
        One row per channel, and a last one called ``total``, with ``gasto``, ``ventas``,
        ``beneficio`` (all sales it caused, times margin, minus spend) with range, and the
        ``probabilidad`` that it earned money.
    """
    spend = model.training_spend()
    sales = model.media_draws()
    weights = np.broadcast_to(np.asarray(margin, dtype=float), (len(spend),))
    earned = np.einsum("dpc,p->dc", sales, weights) - spend.sum().to_numpy()
    sold = sales.sum(axis=1).mean(axis=0)
    names = [*spend.columns, "total"]
    spent = [*spend.sum(), float(spend.to_numpy().sum())]
    rows = []
    for name, paid, revenue, draws in zip(
        names,
        spent,
        [*sold, float(sold.sum())],
        [*earned.T, earned.sum(axis=1)],
        strict=True,
    ):
        mean, low, high = interval(draws, level)
        rows.append(
            {
                "canal": name,
                "gasto": float(paid),
                "ventas": float(revenue),
                "beneficio": mean,
                "beneficio_minimo": low,
                "beneficio_maximo": high,
                "probabilidad": float((draws > 0).mean()),
            }
        )
    return pd.DataFrame(rows)
