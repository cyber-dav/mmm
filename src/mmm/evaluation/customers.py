"""Which channels bring customers who had never bought.

The same calculation is repeated with sales to new customers as the target. Their sales are
first raised to the level of all sales, so that the starting ROAS assumes that every channel
brings as many new customers as the shop itself, and only the data can say otherwise.
"""

from typing import Any

import numpy as np
import pandas as pd

from mmm.config import ClientConfig
from mmm.evaluation.checks import MIN_MEASURABLE, plausibility_checks, sampling_checks
from mmm.features.transforms import Array
from mmm.ingest.schema import NEW_CUSTOMERS, NEW_SALES, SALES
from mmm.models.base import LEVEL, BaseMMM, interval

# With less history, not even all sales can be explained.
MIN_WEEKS = 52
SURE = 0.9
MORE, LESS, UNCLEAR = "mas_nuevos", "menos_nuevos", "dudoso"


def known_periods(table: pd.DataFrame) -> pd.DataFrame:
    """Last stretch of the table in which sales to new customers are known all along."""
    if NEW_SALES not in table:
        return table.iloc[0:0]
    missing = np.flatnonzero(table[NEW_SALES].isna().to_numpy())
    return table.iloc[missing[-1] + 1 if len(missing) else 0 :].reset_index(drop=True)


def enough_history(table: pd.DataFrame, config: ClientConfig) -> bool:
    """Whether there are figures for at least a year, not all of them zero."""
    known = known_periods(table)
    needed = MIN_WEEKS * (7 if config.frequency == "daily" else 1)
    spent = all(known[f"{name}_gasto"].max() > 0 for name in config.channel_names)
    return len(known) >= needed and float(known[NEW_SALES].sum()) > 0 and spent


def new_share(table: pd.DataFrame) -> float:
    """Part of the shop's sales made to new customers."""
    known = known_periods(table)
    return float(known[NEW_SALES].sum() / known[SALES].sum())


def customers_config(config: ClientConfig) -> ClientConfig:
    """Configuration of the second fit.

    Experiments are left out, since they measure sales to everyone.
    """
    return config.model_copy(update={"experiments": [], "brand_searches": None})


def customers_table(table: pd.DataFrame) -> pd.DataFrame:
    """Table of the second fit, with sales to new customers at the level of all sales."""
    known = known_periods(table)
    return known.assign(**{SALES: known[NEW_SALES] / new_share(table)})


def customers_reading(
    second: BaseMMM,
    main: BaseMMM,
    table: pd.DataFrame,
    config: ClientConfig,
    level: float = LEVEL,
) -> dict[str, Any]:
    """Results by channel counting only new customers.

    Args:
        second: Fit made with ``customers_config`` and ``customers_table``.
        main: Fit of all sales.
        table: Canonical table.
        config: Configuration of the client.
        level: Probability inside the ranges.

    Returns:
        ``new_share`` of the shop; ``channels``, with the columns of ``roas()`` and
        ``contributions()`` in sales to new customers, plus ``parte_nuevos`` (part of what the
        channel sells that comes from them), ``coste_cliente`` (spend per new customer, if
        their number is known) and ``resultado``: ``mas_nuevos`` or ``menos_nuevos`` than
        the shop as a whole, or ``dudoso``; and the ``checks`` of the fit.
    """
    share = new_share(table)
    known = known_periods(table)
    value = None
    if NEW_CUSTOMERS in known and known[NEW_CUSTOMERS].notna().all():
        value = float(known[NEW_SALES].sum() / known[NEW_CUSTOMERS].sum())
    new = [draws * share for draws in second.roas_draws()]
    everyone = main.roas_draws()[0]
    parts = {row["canal"]: row for row in second.contributions(level).to_dict("records")}
    rng = np.random.default_rng(config.seed)
    rows = []
    for j, name in enumerate(config.channel_names):
        row: dict[str, Any] = {"canal": name}
        for label, draws in zip(("roas", "roas_marginal"), new, strict=True):
            row |= _range(label, draws[:, j], level)
        part = parts[name]
        for column in ("media", "minimo", "maximo"):
            row[column] = float(part[column]) * share
        row["porcentaje"] = float(part["porcentaje"])
        # The two fits do not share draws, so they are paired at random.
        count = min(len(everyone), len(new[0]))
        ratio = new[0][:count, j] / rng.permutation(everyone[:, j])[:count]
        chance = float((ratio > share).mean())
        middle, low, high = _middle(ratio, level)
        row |= {
            "parte_nuevos": min(middle, 1.0),
            "parte_nuevos_minimo": min(low, 1.0),
            "parte_nuevos_maximo": min(high, 1.0),
            "resultado": MORE if chance >= SURE else LESS if chance <= 1 - SURE else UNCLEAR,
            "medible": row["porcentaje"] * row["minimo"] / row["media"] >= MIN_MEASURABLE,
        }
        if value is not None:
            middle, low, high = _middle(value / new[0][:, j], level)
            row |= {
                "coste_cliente": middle,
                "coste_cliente_minimo": low,
                "coste_cliente_maximo": high,
            }
        rows.append(row)
    checks = [
        *sampling_checks(second),
        *(c for c in plausibility_checks(second, config) if c.status == "fallo"),
    ]
    return {
        "new_share": share,
        "periods": len(known),
        "channels": rows,
        "checks": [check.to_dict() for check in checks],
    }


def _range(label: str, draws: Array, level: float) -> dict[str, float]:
    mean, low, high = interval(draws, level)
    return {label: mean, f"{label}_minimo": low, f"{label}_maximo": high}


def _middle(draws: Array, level: float) -> tuple[float, float, float]:
    """Median and range, since a ratio can have a huge average."""
    _, low, high = interval(draws, level)
    return float(np.median(draws)), low, high
