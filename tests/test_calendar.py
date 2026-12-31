import datetime as dt

import pandas as pd

from mmm.config import CommercialDateConfig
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


def test_commercial_dates_count_their_days_in_every_year() -> None:
    dates = CommercialDateConfig.model_validate(
        {
            "name": "dia_de_la_madre",
            "periods": [
                {"start": "2024-05-06", "end": "2024-05-12"},
                {"start": "2025-05-08", "end": "2025-05-11"},
            ],
        }
    )
    weeks = pd.Series(pd.to_datetime(["2024-04-29", "2024-05-06", "2025-05-05"]))
    table = calendar_features(weeks, "CO", weekly=True, commercial=[dates])
    assert table["dia_de_la_madre"].tolist() == [0.0, 1.0, 4 / 7]
