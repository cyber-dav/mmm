"""What each channel sells, read from how its spend differs between zones.

Every week, the zones where a channel spent more than usual are compared with those where it
spent less. What happens in the whole country at once, such as a campaign or a demand that
nobody wrote down, affects all of them and cancels out, which is what misleads the national
calculation most. The result is given to it as if it were one more experiment.

It only works if spend moves differently from one zone to another, and for reasons other than
the sales of that zone. Where the platform decides, it follows the people who are about to buy,
and the figure comes out too high: in synthetic shops the range then missed the truth in one of
every three channels, and nothing in the data gives it away. So it is used only if a person says
that the spend of each zone is set by hand.
"""

from dataclasses import dataclass, field

import numpy as np
import pandas as pd
from numpy.typing import NDArray
from scipy.stats import t as student  # type: ignore[import-untyped]

from mmm.config import ExperimentConfig
from mmm.features.transforms import Array
from mmm.ingest.schema import DATE, NO_ZONE, SALES, SPEND, ZONE, DataError, media_column
from mmm.models.base import LEVEL

Weeks = NDArray[np.int_]
MIN_ZONES, MIN_WEEKS = 8, 52
# Past weeks whose spend counts, grouped to have fewer figures to estimate.
LAGS = ((0, 0), (1, 1), (2, 3), (4, 7))
# With less movement than this between zones, as a share of spend, there is nothing to compare.
MIN_MOVEMENT = 0.05
# An error above this many times the usual spend says nothing new.
MAX_ERROR = 3.0


@dataclass(frozen=True)
class ZoneReading:
    """What the zones say about one channel.

    Attributes:
        channel: Name in the configuration.
        roas_marginal: Sales of an extra euro, for spend near the usual one: mean, low, high.
        movement: How much spend moves between zones, as a share of the usual one.
        usable: Whether it can be given to the national calculation.
        experiment: The same, as the national calculation needs it.
        notes: Why it cannot be used.
    """

    channel: str
    roas_marginal: tuple[float, float, float]
    movement: float
    usable: bool
    experiment: ExperimentConfig | None
    notes: list[str] = field(default_factory=list)


def read_zones(zones: pd.DataFrame, channels: list[str], level: float = LEVEL) -> list[ZoneReading]:
    """Estimate each channel whose spend is known by zone.

    Args:
        zones: One row per day, or week, and zone.
        channels: Channels of the client.
        level: Probability inside the ranges.
    """
    known = [
        name
        for name in channels
        if media_column(name, SPEND) in zones and zones[media_column(name, SPEND)].notna().all()
    ]
    if not known:
        raise DataError("Ninguna plataforma da el gasto por zona: no hay nada que comparar")
    sales, spend = _panels(zones, known)
    total = sales.sum(axis=1)
    size = total / total.sum()
    # In amounts of the whole country, so that all zones are comparable.
    y = sales / size[:, None]
    # Spend counts as a multiple of what the country spends that week. The sales of a tenth
    # more are about the same in weeks of low and high spend; those of a euro more are not.
    x = {name: _relative(values, size) for name, values in spend.items()}
    weeks = np.arange(LAGS[-1][1], y.shape[1])
    past = np.stack([_window(x[n], weeks, -b, -a) for n in known for a, b in LAGS])
    weights = _zone_weights(past, y[:, weeks], size)
    # Spending twice as much for long raises all the averages by one, so what it sells is
    # the plain sum.
    chooser = np.repeat(np.eye(len(known)), len(LAGS), axis=1)
    effect, error = _estimate(past, y[:, weeks], weights, chooser)

    tail = float(student.ppf((1 + level) / 2, len(size) - 1))
    found = []
    for j, name in enumerate(known):
        usual = float(spend[name].sum(axis=0).mean())
        effect[j], error[j] = effect[j] / usual, error[j] / usual
        residual = _within(x[name][None], weights)[0]
        share = weights / weights.sum()
        movement = float(np.sqrt((share[:, None] * residual**2).sum(axis=0).mean()))
        notes = []
        if movement < MIN_MOVEMENT:
            notes.append(
                "El gasto se reparte casi igual en todas las zonas, así que no hay con qué comparar"
            )
        if not notes and error[j] > MAX_ERROR:
            notes.append("La comparación entre zonas es demasiado imprecisa para aportar algo")
        experiment = None
        if not notes:
            step = float(np.clip(movement, 0.1, 0.5)) * usual
            # The engine only admits sales that move with spend.
            change = max(float(effect[j]), 0.1 * float(error[j])) * 2 * step
            experiment = ExperimentConfig(
                channel=name,
                spend=usual - step,
                spend_change=2 * step,
                sales_change=change,
                sales_error=float(error[j]) * tail / 1.645 * 2 * step,
            )
        found.append(
            ZoneReading(
                channel=name,
                roas_marginal=(
                    float(effect[j]),
                    float(effect[j] - tail * error[j]),
                    float(effect[j] + tail * error[j]),
                ),
                movement=movement,
                usable=experiment is not None,
                experiment=experiment,
                notes=notes,
            )
        )
    return found


def _panels(zones: pd.DataFrame, channels: list[str]) -> tuple[Array, dict[str, Array]]:
    """Sales and spend by zone (rows) and complete week (columns), without tiny zones."""
    rows = zones[zones[ZONE] != NO_ZONE]
    dates = pd.to_datetime(rows[DATE])
    week = dates - pd.to_timedelta(dates.dt.dayofweek, unit="D")
    count = dates.groupby(week).nunique()
    inside = week.isin(count[count == count.max()].index)

    def panel(column: str) -> pd.DataFrame:
        table = rows[inside].groupby([ZONE, week[inside]])[column].sum().unstack()
        return table.fillna(0.0).astype(float)

    sales = panel(SALES)
    # Zones that some week sell nothing are too small to compare.
    kept = sales.index[(sales > 0).all(axis=1)]
    if len(kept) < MIN_ZONES or sales.shape[1] < MIN_WEEKS:
        raise DataError(
            f"Hay {len(kept)} zonas con ventas todas las semanas y {sales.shape[1]} semanas. "
            f"Hacen falta al menos {MIN_ZONES} zonas y {MIN_WEEKS} semanas"
        )
    spend = {name: panel(media_column(name, SPEND)).loc[kept].to_numpy() for name in channels}
    return sales.loc[kept].to_numpy(), spend


def _relative(spend: Array, size: Array) -> Array:
    """Spend of each zone compared with its share of the country's. One if nobody spends."""
    country = spend.sum(axis=0) * size[:, None]
    return np.divide(spend, country, out=np.ones_like(spend), where=country > 0)


def _window(values: Array, weeks: Weeks, first: int, last: int) -> Array:
    """Average of the weeks from ``first`` to ``last``, relative to each one."""
    chosen = weeks[:, None] + np.arange(first, last + 1)
    return np.asarray(values[:, chosen].mean(axis=2), dtype=float)


def _within(values: Array, weights: Array) -> Array:
    """Remove the level and the trend of each zone, and what is common to all each week."""
    length = values.shape[-1]
    line = np.column_stack([np.ones(length), np.linspace(-1, 1, length)])
    basis, _ = np.linalg.qr(line)
    values = values - values @ basis @ basis.T
    share = weights / weights.sum()
    return np.asarray(values - np.einsum("g,...gt->...t", share, values)[..., None, :])


def _solve(x: Array, y: Array, weights: Array) -> Array:
    root = np.sqrt(weights)[:, None]
    design = (_within(x, weights) * root).reshape(len(x), -1).T
    target = (_within(y, weights) * root).ravel()
    return np.asarray(np.linalg.lstsq(design, target, rcond=None)[0])


def _zone_weights(x: Array, y: Array, size: Array) -> Array:
    """Weight of each zone: the steadier its sales, the more it says."""
    weights = np.asarray(size / size.sum())
    for _ in range(3):
        rest = _within(y - np.tensordot(_solve(x, y, weights), x, axes=1), weights)
        variance = (rest**2).mean(axis=1)
        # A zone with a lot of weight looks steadier than it is, since it sets the average.
        variance = variance / np.clip(1 - weights / weights.sum(), 0.3, 1) ** 2
        weights = 1 / variance
        weights = np.minimum(weights / weights.sum(), 0.25)
    return weights


def _estimate(x: Array, y: Array, weights: Array, chooser: Array) -> tuple[Array, Array]:
    """Chosen sums of effects and their error, repeating without each zone in turn."""
    full = chooser @ _solve(x, y, weights)
    count = len(weights)
    without = []
    for left in range(count):
        kept = np.arange(count) != left
        without.append(chooser @ _solve(x[:, kept], y[kept], weights[kept]))
    spread = np.array(without) - full
    return full, np.asarray(np.sqrt((count - 1) / count * (spread**2).sum(axis=0)))
