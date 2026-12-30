import pandas as pd

from mmm.features.design import TREND, Design
from mmm.synthetic import generate


def test_future_rows_use_the_training_scale() -> None:
    shop = generate("base")
    train, future = shop.table.iloc[:130], shop.table.iloc[130:]
    design = Design.from_table(train, shop.config)

    trained = design.transform(train)
    assert trained[TREND].iloc[0] == 0
    assert trained[TREND].iloc[-1] == 1
    assert trained.abs().max().max() <= 1
    assert design.transform(future)[TREND].min() > 1


def test_columns_that_never_vary_are_dropped() -> None:
    shop = generate("base")
    table = shop.table.assign(promocion=0.0)

    assert "promocion" not in Design.from_table(table, shop.config).columns


def test_prices_are_centred_and_promotions_keep_their_zero() -> None:
    shop = generate("base")
    prices = pd.Series(range(len(shop.table)), dtype=float) + 50

    centred = Design.from_table(shop.table.assign(promocion=prices), shop.config)
    promotion = Design.from_table(shop.table, shop.config)

    assert centred.scaling["promocion"][0] == prices.mean()
    assert promotion.scaling["promocion"][0] == 0


def test_daily_data_adds_weekdays_and_survives_serialization() -> None:
    shop = generate("base")
    config = shop.config.model_copy(update={"frequency": "daily"})
    table = shop.table.assign(fecha=pd.date_range("2024-01-01", periods=len(shop.table)))
    design = Design.from_table(table, config)

    assert "dia_6" in design.columns
    assert design.transform(table)["dia_6"].iloc[6] == 1
    assert Design.from_dict(design.to_dict()) == design
