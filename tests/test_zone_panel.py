"""Comparison between zones, on invented shops."""

import pandas as pd
import pytest

from mmm.evaluation.zone_panel import read_zones
from mmm.ingest.build import Dataset
from mmm.ingest.join import ZONES
from mmm.ingest.schema import DataError
from mmm.pipeline import zone_panel
from mmm.synthetic.zones import ZoneShop, generate_zones


@pytest.fixture(scope="module")
def shop() -> ZoneShop:
    return generate_zones("hidden_demand", 7, spend_differences=0.3)


def test_the_range_of_the_next_euro_contains_the_truth_as_often_as_it_says() -> None:
    inside = []
    for seed in range(20):
        shop = generate_zones("hidden_demand", seed, spend_differences=0.3)
        for reading in read_zones(shop.weekly, shop.shop.config.channel_names):
            _, low, high = reading.roas_marginal
            inside.append(low <= shop.marginal_roas[reading.channel] <= high)
    # Eighty ranges of 90 %: by pure chance, fewer than 65 would be right once in 300 times.
    assert sum(inside) >= 65


def test_days_and_weeks_say_the_same(shop: ZoneShop) -> None:
    days = read_zones(shop.daily, ["meta_ads"])[0]
    weeks = read_zones(shop.weekly, ["meta_ads"])[0]
    assert days.roas_marginal == pytest.approx(weeks.roas_marginal)


def test_equal_spend_everywhere_says_nothing() -> None:
    shop = generate_zones("base", 7, spend_differences=0.01)
    found = read_zones(shop.weekly, ["meta_ads"])[0]
    assert not found.usable
    assert "casi igual" in found.notes[0]


def test_missing_zones_or_spend_are_explained(shop: ZoneShop) -> None:
    few = shop.weekly[shop.weekly["zona"] < "zona_05"]
    with pytest.raises(DataError, match="zonas"):
        read_zones(few, ["meta_ads"])
    unknown = shop.weekly.assign(meta_ads_gasto=float("nan"))
    with pytest.raises(DataError, match="gasto por zona"):
        read_zones(unknown, ["meta_ads"])
    assert [r.channel for r in read_zones(unknown, ["meta_ads", "tiktok"])] == ["tiktok"]


def test_the_readings_are_saved_or_explained(shop: ZoneShop) -> None:
    config = shop.shop.config
    assert zone_panel(config, Dataset(shop.shop.table, [], "x")) is None
    saved = zone_panel(config, Dataset(shop.shop.table, [], "x", {ZONES: shop.daily}))
    assert saved is not None and saved["error"] is None
    assert {row["canal"] for row in saved["channels"] if row["util"]} >= {"meta_ads"}
    short = Dataset(shop.shop.table, [], "x", {ZONES: pd.DataFrame(shop.daily.head(300))})
    problem = zone_panel(config, short)
    assert problem is not None and "zonas" in problem["error"]
