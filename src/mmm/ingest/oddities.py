"""Weeks that look wrong: sales or spend that nothing in the data explains.

A stockout, a wholesale order or a typing mistake that nobody wrote down ends up credited
to some channel, and the checks made after the fit do not notice.
"""

from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np
import pandas as pd

from mmm.config import ClientConfig
from mmm.features.design import Design
from mmm.features.transforms import Array, adstock, geometric_weights
from mmm.ingest.schema import DATE, GEO, SALES, SPEND, media_column

MIN_WEEKS = 40
# A week is odd if it is this many times the usual miss, and by this share of its sales.
MAX_SCORE = 4.0
MIN_GAP = 0.2
# A jump compares this many weeks on both sides.
JUMP_WEEKS = 10
MIN_JUMP = 0.15
# Spend against the median of the weeks around it.
SPEND_FACTOR = 5.0
SPEND_SCORE = 4.0
# And it must be clearly the highest of all, so only the clearest mistake is reported.
SPEND_RECORD = 1.3
NEIGHBOURS = 4


@dataclass(frozen=True)
class OddWeek:
    """A week whose sales are far from the expected ones. ``gap`` is a share of these."""

    date: pd.Timestamp
    gap: float


def by_week(table: pd.DataFrame, config: ClientConfig) -> pd.DataFrame:
    """Average of each complete week, starting on Monday, if the table is daily."""
    if config.frequency == "weekly":
        return table.reset_index(drop=True)
    monday = table[DATE] - pd.to_timedelta(table[DATE].dt.day_of_week, unit="D")
    groups = table.drop(columns=[DATE, GEO], errors="ignore").groupby(monday.rename(DATE))
    return groups.mean()[groups.size() == 7].reset_index()


def odd_sales(weeks: pd.DataFrame, config: ClientConfig) -> tuple[list[OddWeek], OddWeek | None]:
    """Weeks with unexplained sales, and the clearest lasting jump if there is one.

    The jump carries the first week of the new level.
    """
    sales = weeks[SALES].to_numpy(dtype=float)
    if len(weeks) < MIN_WEEKS or (sales <= 0).all():
        return [], None
    expected = _expected(weeks, config)
    miss = sales - expected
    spread = 1.4826 * float(np.median(np.abs(miss - np.median(miss))))
    gap = miss / np.maximum(expected, sales.mean() / 10)
    odd = (np.abs(miss) > MAX_SCORE * spread) & (np.abs(gap) > MIN_GAP)
    jump = _jump(weeks[DATE], gap)
    found = [OddWeek(weeks[DATE].iloc[i], float(gap[i])) for i in np.flatnonzero(odd)]
    return found, jump


def odd_spend(weeks: pd.DataFrame, channel: str, planned: Sequence[str] = ()) -> list[OddWeek]:
    """Weeks whose spend is several times that of the weeks around it.

    Black Friday, Christmas and the client's own dates are left out: they are planned peaks.
    """
    spend = weeks[media_column(channel, SPEND)].to_numpy(dtype=float)
    peak = weeks[["black_friday", "navidad", *planned]].to_numpy(dtype=float).max(axis=1) > 0
    usual = np.zeros(len(spend))
    for i in range(len(spend)):
        around = np.r_[spend[max(i - NEIGHBOURS, 0) : i], spend[i + 1 : i + 1 + NEIGHBOURS]]
        usual[i] = np.median(around) if len(around) else 0.0
    active = (spend > 0) & (usual > 0)
    times = np.divide(spend, usual, out=np.ones(len(spend)), where=active)
    # A channel whose spend always swings a lot needs a bigger jump to be odd.
    swing = 1.4826 * float(np.median(np.abs(np.log(times[active])))) if active.any() else 0.0
    second = float(np.sort(spend)[-2]) if len(spend) > 1 else 0.0
    record = (spend == spend.max()) & (spend > SPEND_RECORD * second)
    odd = ~peak & record & (times > max(SPEND_FACTOR, np.exp(SPEND_SCORE * swing)))
    return [OddWeek(weeks[DATE].iloc[i], float(times[i] - 1)) for i in np.flatnonzero(odd)]


def _expected(weeks: pd.DataFrame, config: ClientConfig) -> Array:
    """Usual sales of each week, from a regression that gives little weight to odd weeks."""
    weekly = config.model_copy(update={"frequency": "weekly"})
    design = Design.from_table(weeks, weekly).transform(weeks)
    angle = 2 * np.pi * weeks[DATE].dt.day_of_year.to_numpy() / 365.25
    columns = [np.ones(len(weeks)), *design.to_numpy(dtype=float).T]
    columns += [f(k * angle) for k in (1, 2) for f in (np.sin, np.cos)]
    for channel in config.channel_names:
        spend = weeks[media_column(channel, SPEND)].to_numpy(dtype=float)
        if spend.max() > 0:
            carried = adstock(spend / spend.max(), geometric_weights(0.4, 4))
            columns.append(np.sqrt(carried))
    x = np.column_stack(columns)
    y = weeks[SALES].to_numpy(dtype=float)
    weights = np.ones(len(y))
    fitted = np.full(len(y), float(np.median(y)))
    for _ in range(30):
        root = np.sqrt(weights)[:, None]
        fitted = x @ np.linalg.lstsq(x * root, y * root[:, 0], rcond=None)[0]
        miss = np.abs(y - fitted)
        limit = 1.5 * max(1.4826 * float(np.median(miss)), 1e-9 * float(np.abs(y).max()))
        # Far weeks stop counting altogether, so a long stockout cannot hide itself.
        weights = np.where(miss > 4 * limit, 1e-6, limit / np.maximum(miss, limit))
    return np.asarray(fitted, dtype=float)


def _jump(dates: pd.Series, gap: Array) -> OddWeek | None:
    best: OddWeek | None = None
    for i in range(JUMP_WEEKS, len(gap) - JUMP_WEEKS + 1):
        change = float(np.median(gap[i : i + JUMP_WEEKS]) - np.median(gap[i - JUMP_WEEKS : i]))
        if abs(change) > max(MIN_JUMP, abs(best.gap) if best else 0):
            best = OddWeek(dates.iloc[i], change)
    return best
