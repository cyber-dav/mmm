"""Which experiment would narrow the ranges most, before spending money on it.

Each simulation is taken in turn as the truth, the experiment is measured with its error,
and the rest of the simulations are weighed by how well they agree with that measure.
"""

from dataclasses import dataclass

import numpy as np
import pandas as pd

from mmm.features.transforms import Array
from mmm.models.base import LEVEL, BaseMMM
from mmm.optimization.budget import usual_plan

# Size of the measuring error, as a share of what the channel sells. A guess: it depends on
# the zones, the weeks and how steady sales are.
ERROR = 0.2
TRUTHS = 200


@dataclass(frozen=True)
class Design:
    """Spend of each half of the zones, as a multiple of the usual one."""

    key: str
    low: float
    high: float


DESIGNS = (Design("apagar", 0.0, 1.0), Design("subir_y_bajar", 0.5, 1.5))


def plan_experiments(model: BaseMMM, error: float = ERROR, level: float = LEVEL) -> pd.DataFrame:
    """Expected ranges after testing each channel in each way.

    Args:
        model: Fitted model.
        error: Measuring error of the experiment, as a share of what the channel sells.
        level: Probability inside the ranges.

    Returns:
        One row per channel and design, the most useful first. ``ancho`` is the width of
        the range today and ``ancho_despues`` the expected one, for the ROAS and for the
        next euro. ``dinero`` is the width that disappears from the next euro times spend.
    """
    if error <= 0:
        raise ValueError("El error de medida debe ser mayor que cero")
    usual = usual_plan(model)
    average, marginal = model.roas_draws()
    levels = np.array([0.0, 0.5, 1.0, 1.5])
    sales = model.steady_draws(levels[:, None] * usual.to_numpy(dtype=float))
    at = {float(level): i for i, level in enumerate(levels)}
    rows = []
    for j, name in enumerate(usual.index):
        if usual[name] <= 0:
            continue
        noise = error * float(sales[:, at[1.0], j].mean())
        for design in DESIGNS:
            change = sales[:, at[design.high], j] - sales[:, at[design.low], j]
            before, after = _width(marginal[:, j], change, noise, level)
            roas_before, roas_after = _width(average[:, j], change, noise, level)
            rows.append(
                {
                    "canal": name,
                    "prueba": design.key,
                    "ancho": before,
                    "ancho_despues": after,
                    "roas_ancho": roas_before,
                    "roas_ancho_despues": roas_after,
                    "dinero": (before - after) * float(usual[name]),
                }
            )
    return pd.DataFrame(rows).sort_values("dinero", ascending=False, ignore_index=True)


def _width(draws: Array, change: Array, noise: float, level: float) -> tuple[float, float]:
    """Width of a range today and, on average, after measuring ``change``."""
    tail = (1 - level) / 2
    order = np.argsort(draws)
    values, sorted_change = draws[order], change[order]
    rng = np.random.default_rng(0)
    truths = rng.choice(change, TRUTHS)
    measured = truths + rng.normal(0, noise, TRUTHS)
    widths = []
    for result in measured:
        weights = np.exp(-0.5 * ((sorted_change - result) / noise) ** 2)
        share = np.cumsum(weights) / weights.sum()
        low, high = np.searchsorted(share, [tail, 1 - tail])
        widths.append(values[min(high, len(values) - 1)] - values[low])
    now = np.quantile(draws, [tail, 1 - tail])
    return float(now[1] - now[0]), float(np.mean(widths))
