import numpy as np
import pandas as pd

from mmm.features.design import SHARED, TREND, Design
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


def test_shared_demand_is_what_the_channels_have_in_common() -> None:
    shop = generate("hidden_demand")
    config = shop.config.model_copy(update={"shared_demand": True})
    design = Design.from_table(shop.table, config)
    factor = design.transform(shop.table)[SHARED]

    assert SHARED not in Design.from_table(shop.table, shop.config).columns
    assert np.corrcoef(factor, shop.contributions["demanda_oculta"])[0, 1] > 0.7
    assert Design.from_dict(design.to_dict()) == design
    # A paused channel says nothing about demand.
    paused = shop.table.assign(meta_ads_gasto=0.0)
    others = design.transform(paused)[SHARED]
    assert others.notna().all()
    assert np.corrcoef(others, factor)[0, 1] > 0.8


def test_two_channels_are_too_few_for_shared_demand() -> None:
    shop = generate("base")
    config = shop.config.model_copy(
        update={"shared_demand": True, "channels": shop.config.channels[:2]}
    )
    assert SHARED not in Design.from_table(shop.table, config).columns
