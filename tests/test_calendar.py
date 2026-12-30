import datetime as dt

import pandas as pd

from mmm.features.calendar import black_friday, calendar_features


def test_black_friday_dates() -> None:
    assert black_friday(2023) == dt.date(2023, 11, 24)
    assert black_friday(2024) == dt.date(2024, 11, 29)
    assert black_friday(2025) == dt.date(2025, 11, 28)


def test_weekly_shares() -> None:
    weeks = pd.Series(pd.to_datetime(["2024-11-25", "2024-12-02", "2024-12-23", "2024-12-30"]))
    table = calendar_features(weeks, "ES", weekly=True)
    assert table["black_friday"].tolist() == [1.0, 1 / 7, 0.0, 0.0]
    assert table["navidad"].tolist() == [1 / 7, 1.0, 1.0, 1.0]
    assert table["festivos"].tolist()[2:] == [1 / 7, 1 / 7]


def test_daily_and_country() -> None:
    day = pd.Series(pd.to_datetime(["2024-07-14", "2024-10-12"]))
    assert calendar_features(day, "FR", weekly=False)["festivos"].tolist() == [1.0, 0.0]
    assert calendar_features(day, "ES", weekly=False)["festivos"].tolist() == [0.0, 1.0]
