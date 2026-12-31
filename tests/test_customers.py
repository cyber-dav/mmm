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


class Exact:
    """Calculation that knows what each channel sold every week."""

    def __init__(self, shop: SyntheticData) -> None:
        sold = shop.contributions[shop.config.channel_names].to_numpy()
        doubt = np.exp(np.random.default_rng(3).normal(0, 0.01, (600, 1, 1)))
        self.sold = doubt * sold
        self.roas = np.array([shop.roas[name] for name in shop.config.channel_names]) * doubt[:, 0]

    def media_draws(self) -> Array:
        return np.asarray(self.sold, dtype=float)

    def roas_draws(self) -> tuple[Array, Array]:
        return self.roas, self.roas / 2


@pytest.fixture
def shop() -> SyntheticData:
    return with_customers(generate("base")).shop


def spend_of(shop: SyntheticData) -> pd.DataFrame:
    names = shop.config.channel_names
    return pd.DataFrame({name: shop.table[f"{name}_gasto"] for name in names})


def test_only_the_last_stretch_with_figures_is_used(shop: SyntheticData) -> None:
    table = shop.table.copy()
    table.loc[:30, "ventas_nuevos"] = np.nan
    assert len(known_periods(table)) == len(table) - 31
    assert enough_history(table, shop.config)
    table.loc[120, "ventas_nuevos"] = np.nan
    assert not enough_history(table, shop.config)
    assert not enough_history(generate("base").table, shop.config)


def test_channels_that_bring_more_new_customers_than_the_shop(shop: SyntheticData) -> None:
    share = new_share(shop.table)
    assert NEW_IN_BASE < share < 0.6
    model = cast(BaseMMM, Exact(shop))
    # Almost all that Meta sells comes from them, and hardly any of what Google does.
    parts = {"meta_ads": 0.9, "google_ads": 0.05, "youtube": share, "tiktok": share}
    new = 30_000 + 5_000 * shop.table["promocion"]
    new += sum(part * shop.contributions[name] for name, part in parts.items())
    table = shop.table.assign(ventas_nuevos=new, clientes_nuevos=new / 60)
    share = new_share(table)
    found = customers_reading(model, table, shop.config)
    rows = {row["canal"]: row for row in found["channels"]}
    assert found["new_share"] == pytest.approx(share)
    assert rows["meta_ads"]["resultado"] == MORE
    assert rows["google_ads"]["resultado"] == LESS
    assert rows["meta_ads"]["parte_nuevos"] == pytest.approx(0.9, abs=0.03)
    assert rows["meta_ads"]["roas"] == pytest.approx(0.9 * shop.roas["meta_ads"], rel=0.05)
    cost = 60 / (0.9 * shop.roas["meta_ads"])
    assert rows["meta_ads"]["coste_cliente"] == pytest.approx(cost, rel=0.05)
    json.dumps(found)


def test_brand_search_is_never_clear() -> None:
    shop = with_customers(generate("brand_search")).shop
    found = customers_reading(cast(BaseMMM, Exact(shop)), shop.table, shop.config)
    rows = {row["canal"]: row for row in found["channels"]}
    assert rows["google_marca"]["resultado"] == "dudoso"
    assert rows["meta_ads"]["resultado"] == MORE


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
