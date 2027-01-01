"""Calendar of fortnights with each channel low or high, so that the model learns more.

A shop that always advertises never shows what it would sell without doing so, and the model
has to guess it. Lowering and raising each channel by fortnights, in an order drawn in
advance, shows it, and nothing that happens to demand can be taken for the merit of a channel.
See docs/research/total_precision.md.
"""

import datetime as dt
from collections.abc import Sequence
from dataclasses import dataclass
from itertools import combinations
from typing import Any

import numpy as np
import pandas as pd

from mmm.config import CommercialDateConfig
from mmm.ingest.schema import DataError
from mmm.optimization.zone_tests import quiet_start

WEEKS, BLOCK = 12, 2
# Part of the usual spend in the low fortnights. The high ones get what is missing up to double.
# With a quarter of the spend instead of none, the trials hardly gained anything.
LOW = 0.0
# The usual spend is that of the last quarter.
RECENT = 13


@dataclass(frozen=True)
class PulsePlan:
    """Spend per week of each channel, by fortnight.

    Attributes:
        start: First day, a Monday.
        end: Last day, a Sunday.
        rows: One per fortnight, with ``desde``, ``hasta`` and the weekly money by channel.
        usual: Usual weekly spend of each channel, the same as the average of its rows.
        low: Level of the low fortnights, as a share of the usual spend.
    """

    start: dt.date
    end: dt.date
    rows: list[dict[str, Any]]
    usual: dict[str, float]
    low: float

    def to_dict(self) -> dict[str, Any]:
        """Plain types, to save it."""
        rows = [
            {**row, "desde": row["desde"].isoformat(), "hasta": row["hasta"].isoformat()}
            for row in self.rows
        ]
        return {
            **vars(self),
            "start": self.start.isoformat(),
            "end": self.end.isoformat(),
            "rows": rows,
        }


def plan_pulses(
    spend: pd.DataFrame,
    after: dt.date,
    country: str = "ES",
    commercial: Sequence[CommercialDateConfig] = (),
    low: float = LOW,
    seed: int = 42,
) -> PulsePlan:
    """Draw the calendar for the next quiet weeks.

    Args:
        spend: Weekly spend so far, one column per channel.
        after: The calendar starts after this day.
        country: For public holidays and campaigns.
        commercial: Other dates with unusual sales, to be avoided.
        low: Part of the usual spend in the low fortnights: 0 switches the channel off.
        seed: Seed of the draw.

    Each channel spends the same as usual in total, since it is low in half of the
    fortnights and high in the other half.
    """
    if not 0 <= low < 1:
        raise ValueError("El nivel bajo debe estar entre 0 y 1")
    usual = spend.tail(RECENT).mean()
    usual = usual[usual > 0]
    if usual.empty:
        raise DataError("Ningún canal tiene gasto en las últimas semanas")
    high = _draw(len(usual), np.random.default_rng(seed))
    start = quiet_start(after, WEEKS, country, commercial)
    rows = []
    for i in range(WEEKS // BLOCK):
        first = start + dt.timedelta(weeks=i * BLOCK)
        levels = np.where(high[:, i], 2 - low, low)
        money = {str(c): float(u * n) for (c, u), n in zip(usual.items(), levels, strict=True)}
        rows.append({"desde": first, "hasta": first + dt.timedelta(weeks=BLOCK, days=-1), **money})
    return PulsePlan(
        start=start,
        end=start + dt.timedelta(weeks=WEEKS, days=-1),
        rows=rows,
        usual={str(c): float(u) for c, u in usual.items()},
        low=low,
    )


def _draw(channels: int, rng: np.random.Generator) -> np.ndarray:
    """Which fortnights are high, by channel, with as little in common as possible."""
    count = WEEKS // BLOCK
    halves = [
        [i in chosen for i in range(count)] for chosen in combinations(range(count), count // 2)
    ]
    every = np.array(halves)
    best, least = every[rng.permutation(len(every))[:channels]], np.inf
    for _ in range(200):
        group = every[rng.choice(len(every), channels, replace=channels > len(every))]
        signs = np.where(group, 1.0, -1.0)
        shared = np.abs(signs @ signs.T / count)
        score = float((shared**2).sum())
        if score < least:
            best, least = group, score
    return np.asarray(best)
