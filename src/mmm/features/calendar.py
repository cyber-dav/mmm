"""Calendar variables: public holidays, Black Friday and the Christmas campaign."""

import datetime as dt
from collections.abc import Sequence

import holidays
import numpy as np
import pandas as pd

from mmm.config import CommercialDateConfig


def black_friday(year: int) -> dt.date:
    """Return the day after the fourth Thursday of November."""
    first = dt.date(year, 11, 1)
    first_thursday = first + dt.timedelta(days=(3 - first.weekday()) % 7)
    return first_thursday + dt.timedelta(days=22)


def calendar_features(
    dates: pd.Series,
    country: str,
    weekly: bool,
    commercial: Sequence[CommercialDateConfig] = (),
) -> pd.DataFrame:
    """Share of each period's days that fall on each special date.

    Black Friday runs from its Monday to Cyber Monday; the Christmas campaign, from
    1 December to 5 January, the eve of Epiphany. Each commercial date of the client adds
    its own column.
    """
    length = 7 if weekly else 1
    first = pd.DatetimeIndex(dates)
    years = range(int(first.year.min()), int(first.year.max()) + 2)
    public = holidays.country_holidays(country, years=years)
    sales_week = {
        black_friday(year) + dt.timedelta(days=offset) for year in years for offset in range(-4, 4)
    }

    def share(test: list[list[bool]]) -> np.ndarray:
        return np.asarray(test, dtype=float).mean(axis=1)

    days = [[(day + pd.Timedelta(days=n)).date() for n in range(length)] for day in first]
    return pd.DataFrame(
        {
            "festivos": share([[day in public for day in period] for period in days]),
            "black_friday": share([[day in sales_week for day in period] for period in days]),
            "navidad": share(
                [
                    [day.month == 12 or (day.month == 1 and day.day <= 5) for day in period]
                    for period in days
                ]
            ),
        }
        | {
            date.name: share(
                [
                    [any(p.start <= day <= p.end for p in date.periods) for day in period]
                    for period in days
                ]
            )
            for date in commercial
        },
        index=dates.index,
    )
