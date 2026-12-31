"""New customers and profit, with calculations whose result is known."""

import json
from typing import cast

import numpy as np
import pandas as pd
import pytest

from mmm.evaluation.customers import (
    LESS,
    MORE,
    customers_reading,
    customers_table,
    enough_history,
    known_periods,
    new_share,
)
from mmm.features.transforms import Array
from mmm.models.base import BaseMMM
from mmm.optimization.margins import channel_profit, observed_margin
from mmm.synthetic import SyntheticData, generate
from mmm.synthetic.customers import MARGIN, NEW_IN_BASE, with_customers


class Known:
    """Channels that sell a known amount per euro, with a small doubt."""

    def __init__(self, returns: list[float], spend: pd.DataFrame, doubt: float = 0.02) -> None:
        rng = np.random.default_rng(int(sum(returns) * 100))
        self.draws = np.array(returns) * np.exp(rng.normal(0, doubt, (1000, len(returns))))
        self.spend = spend

    def training_spend(self) -> pd.DataFrame:
        return self.spend

    def roas_draws(self) -> tuple[Array, Array]:
        return self.draws, self.draws / 2

    def media_draws(self) -> Array:
        return np.asarray(self.draws[:, None, :] * self.spend.to_numpy()[None], dtype=float)

    def contributions(self, level: float = 0.9) -> pd.DataFrame:
        sold = self.draws.mean(axis=0) * self.spend.sum().to_numpy()
        return pd.DataFrame(
            {
                "canal": self.spend.columns,
                "media": sold,
                "minimo": 0.9 * sold,
                "maximo": 1.1 * sold,
                "porcentaje": 0.1,
            }
        )

    def roas(self) -> pd.DataFrame:
        return pd.DataFrame({"canal": self.spend.columns, "roas": self.draws.mean(axis=0)})

    def control_effects(self) -> pd.DataFrame:
        return pd.DataFrame(columns=["variable", "media", "minimo", "maximo"])

    def sampling_quality(self) -> dict[str, float]:
        return {"rhat": 1.0, "ess": 4000.0, "divergences": 0.0}


@pytest.fixture
def shop() -> SyntheticData:
    return with_customers(generate("base")).shop


def spend_of(shop: SyntheticData) -> pd.DataFrame:
    names = shop.config.channel_names
    return pd.DataFrame({name: shop.table[f"{name}_gasto"] for name in names})


def test_the_second_target_has_the_level_of_all_sales(shop: SyntheticData) -> None:
    table = customers_table(shop.table)
    assert table["ventas"].sum() == pytest.approx(shop.table["ventas"].sum())
    assert NEW_IN_BASE < new_share(shop.table) < 0.6


def test_only_the_last_stretch_with_figures_is_used(shop: SyntheticData) -> None:
    table = shop.table.copy()
    table.loc[:30, "ventas_nuevos"] = np.nan
    assert len(known_periods(table)) == len(table) - 31
    assert enough_history(table, shop.config)
    table.loc[120, "ventas_nuevos"] = np.nan
    assert not enough_history(table, shop.config)
    assert not enough_history(generate("base").table, shop.config)


def test_channels_that_bring_more_new_customers_than_the_shop(shop: SyntheticData) -> None:
    share, spend = new_share(shop.table), spend_of(shop)
    main = cast(BaseMMM, Known([2.0, 2.0, 2.0, 2.0], spend))
    # In the second fit everything is raised to the level of all sales.
    second = cast(BaseMMM, Known([3.0, 1.0, 2.0, 2.01], spend))
    found = customers_reading(second, main, shop.table, shop.config)
    rows = {row["canal"]: row for row in found["channels"]}
    assert rows["meta_ads"]["resultado"] == MORE
    assert rows["google_ads"]["resultado"] == LESS
    assert rows["youtube"]["resultado"] == "dudoso"
    assert rows["meta_ads"]["roas"] == pytest.approx(3 * share, rel=0.02)
    assert rows["meta_ads"]["parte_nuevos"] == pytest.approx(1.5 * share, rel=0.02)
    # The synthetic order is worth 60, so a customer costs 60 over the ROAS.
    assert rows["meta_ads"]["coste_cliente"] == pytest.approx(60 / (3 * share), rel=0.02)
    json.dumps(found)


def test_margin_comes_from_products_with_a_known_cost(shop: SyntheticData) -> None:
    found = observed_margin(shop.table)
    assert found is not None
    # Discounts take the margin below the usual one.
    assert MARGIN - 0.1 < found.margin < MARGIN
    assert found.reliable
    assert len(found.by_period) == len(shop.table)
    partial = shop.table.assign(
        ventas_con_coste=shop.table["ventas"] / 2, beneficio_bruto=shop.table["ventas"] / 4
    )
    half = observed_margin(partial)
    assert half is not None
    assert half.margin == pytest.approx(0.5)
    assert not half.reliable
    assert observed_margin(generate("base").table) is None


def test_profit_uses_the_margin_of_each_week(shop: SyntheticData) -> None:
    spend = spend_of(shop)
    model = cast(BaseMMM, Known([4.0, 1.0, 2.0, 2.0], spend))
    same = channel_profit(model, 0.5).set_index("canal")
    assert same.loc["meta_ads", "beneficio"] == pytest.approx(spend["meta_ads"].sum(), rel=0.01)
    assert same.loc["google_ads", "probabilidad"] == 0
    assert same.loc["total", "beneficio"] == pytest.approx(same["beneficio"].iloc[:-1].sum())
    weekly = np.where(np.arange(len(spend)) % 2, 1.0, 0.0)
    varied = channel_profit(model, weekly).set_index("canal")
    paid = spend["meta_ads"].to_numpy()
    expected = 4 * (paid * weekly).sum() - paid.sum()
    assert varied.loc["meta_ads", "beneficio"] == pytest.approx(expected, rel=0.03)
