"""Which channels bring customers who had never bought.

The main calculation says how much each channel sold every week. Here sales to new customers
are explained with those same figures, to see which part of each one comes from them. The
starting point is that every channel brings as many as the shop itself, and only the data can
say otherwise. Repeating the whole calculation with those sales as the target was tried first:
the doubt of both was added up and nothing was ever clear.
"""

from typing import Any

import numpy as np
import pandas as pd
from numpy.typing import NDArray

from mmm.config import ClientConfig
from mmm.features.design import Design
from mmm.features.transforms import Array
from mmm.ingest.schema import DATE, NEW_CUSTOMERS, NEW_SALES, SALES
from mmm.models.base import LEVEL, BaseMMM, interval
from mmm.optimization.budget import unproven

# With less history, not even all sales can be explained.
MIN_WEEKS = 52
SURE = 0.9
# How far from the shop's a channel's part of new customers may be, before seeing the data.
SPREAD = 0.25
DRAWS = 500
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


def customers_reading(
    model: BaseMMM, table: pd.DataFrame, config: ClientConfig, level: float = LEVEL
) -> dict[str, Any]:
    """Results by channel counting only new customers.

    Args:
        model: Fit of all sales.
        table: Canonical table of the fit.
        config: Configuration of the client.
        level: Probability inside the ranges.

    Returns:
        ``new_share`` of the shop, ``periods`` used and ``channels``. Each channel has the
        columns of ``roas()`` in sales to new customers, ``parte_nuevos`` (part of what the
        channel sells that comes from them), ``coste_cliente`` (spend per new customer, if
        their number is known), all with ranges, and ``resultado``: ``mas_nuevos`` or
        ``menos_nuevos`` than the shop as a whole, or ``dudoso``. Do not show the figures
        of a channel whose ``fiable`` is false: the main calculation overrates it.
    """
    share = new_share(table)
    known = known_periods(table)
    value = None
    if NEW_CUSTOMERS in known and known[NEW_CUSTOMERS].notna().all():
        value = float(known[NEW_SALES].sum() / known[NEW_CUSTOMERS].sum())
    parts, chosen = _parts(model, table, known, config, share)
    average, marginal = (draws[chosen] for draws in model.roas_draws())
    doubtful = unproven(config)
    rows = []
    for j, name in enumerate(config.channel_names):
        part = parts[:, j]
        chance = float((part > share).mean())
        new = part * average[:, j]
        row: dict[str, Any] = {"canal": name, "fiable": name not in doubtful}
        row |= _range("roas", new, level) | _range("roas_marginal", part * marginal[:, j], level)
        row |= _range("parte_nuevos", part, level)
        # The main calculation gives brand search sales that were coming anyway, so what is
        # derived from it cannot be clear either.
        row["resultado"] = (
            UNCLEAR
            if name in doubtful
            else MORE
            if chance >= SURE
            else LESS
            if chance <= 1 - SURE
            else UNCLEAR
        )
        if value is not None:
            # The middle of a ratio, since its average can be huge.
            low, middle, high = np.quantile(value / new, [(1 - level) / 2, 0.5, (1 + level) / 2])
            row |= {
                "coste_cliente": float(middle),
                "coste_cliente_minimo": float(low),
                "coste_cliente_maximo": float(high),
            }
        rows.append(row)
    return {"new_share": share, "periods": len(known), "channels": rows}


def _parts(
    model: BaseMMM, table: pd.DataFrame, known: pd.DataFrame, config: ClientConfig, share: float
) -> tuple[Array, NDArray[np.int_]]:
    """Draws of the part of each channel's sales that comes from new customers.

    For each draw of what the channels sold every week, sales to new customers are explained
    with them and with the rest of the factors, and one possible answer is drawn.
    """
    media = model.media_draws()[:, len(table) - len(known) :]
    rng = np.random.default_rng(config.seed)
    chosen = rng.permutation(len(media))[:DRAWS]
    new = known[NEW_SALES].to_numpy(dtype=float)
    scale = new.mean()
    others = _others(known, config)
    count = media.shape[2]
    middle = np.concatenate([np.full(count, share), np.zeros(others.shape[1])])
    precision = np.concatenate(
        [np.full(count, 1 / SPREAD**2), np.full(others.shape[1], 1 / 2.0**2)]
    )
    out = np.empty((len(chosen), count))
    for i, draw in enumerate(chosen):
        x = np.column_stack([media[draw] / scale, others])
        y = new / scale
        variance = 0.05**2
        for _ in range(4):
            covariance = np.linalg.inv(x.T @ x / variance + np.diag(precision))
            mean = covariance @ (x.T @ y / variance + precision * middle)
            variance = float(((y - x @ mean) ** 2).sum()) / max(len(y) - x.shape[1], 1)
        found = rng.multivariate_normal(mean, covariance)[:count]
        out[i] = np.clip(found, 0.01, 1.0)
    return out, chosen


def _others(known: pd.DataFrame, config: ClientConfig) -> Array:
    """Everything but advertising: level, trend, dates, controls and time of the year."""
    design = Design.from_table(known, config).transform(known).to_numpy(dtype=float)
    angle = 2 * np.pi * known[DATE].dt.dayofyear.to_numpy() / 365.25
    waves = [f(k * angle) for k in (1, 2) for f in (np.sin, np.cos)]
    return np.column_stack([np.ones(len(known)), design, *waves])


def _range(label: str, draws: Array, level: float) -> dict[str, float]:
    mean, low, high = interval(draws, level)
    return {label: mean, f"{label}_minimo": low, f"{label}_maximo": high}
