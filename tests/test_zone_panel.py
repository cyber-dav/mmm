"""Comparison between zones, on invented shops."""

import pandas as pd
import pytest

from mmm.config import ClientConfig
from mmm.evaluation.zone_panel import read_zones
from mmm.ingest.build import Dataset
from mmm.ingest.join import ZONES
from mmm.ingest.schema import DataError
from mmm.pipeline import with_zone_evidence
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


def test_what_the_zones_say_is_given_for_the_usual_spend(shop: ZoneShop) -> None:
    reading = read_zones(shop.weekly, ["meta_ads"])[0]
    given = reading.experiment
    assert reading.usable and given is not None
    middle = given.spend + given.spend_change / 2
    assert middle == pytest.approx(shop.shop.table["meta_ads_gasto"].mean(), rel=0.03)
    assert given.sales_change / given.spend_change == pytest.approx(reading.roas_marginal[0])


def test_days_and_weeks_say_the_same(shop: ZoneShop) -> None:
    days = read_zones(shop.daily, ["meta_ads"])[0]
    weeks = read_zones(shop.weekly, ["meta_ads"])[0]
    assert days.roas_marginal == pytest.approx(weeks.roas_marginal)


def test_equal_spend_everywhere_says_nothing() -> None:
    shop = generate_zones("base", 7, spend_differences=0.01)
    found = read_zones(shop.weekly, ["meta_ads"])[0]
    assert not found.usable
    assert found.experiment is None
    assert "casi igual" in found.notes[0]


def test_missing_zones_or_spend_are_explained(shop: ZoneShop) -> None:
    few = shop.weekly[shop.weekly["zona"] < "zona_05"]
    with pytest.raises(DataError, match="zonas"):
        read_zones(few, ["meta_ads"])
    unknown = shop.weekly.assign(meta_ads_gasto=float("nan"))
    with pytest.raises(DataError, match="gasto por zona"):
        read_zones(unknown, ["meta_ads"])
    assert [r.channel for r in read_zones(unknown, ["meta_ads", "tiktok"])] == ["tiktok"]


def test_zones_are_used_only_if_someone_sets_their_spend(shop: ZoneShop) -> None:
    data = Dataset(shop.shop.table, [], "x", {ZONES: shop.daily})
    config: ClientConfig = shop.shop.config
    assert with_zone_evidence(config, data) == (config, None)
    by_hand = config.model_copy(update={"zones_by_hand": True})
    given, saved = with_zone_evidence(by_hand, data)
    assert saved is not None
    used = [row["canal"] for row in saved["channels"] if row["usado"]]
    assert [e.channel for e in given.zone_evidence] == used
    assert "meta_ads" in used
    assert ClientConfig.model_validate(given.model_dump()) == given

    short = Dataset(shop.shop.table, [], "x", {ZONES: pd.DataFrame(shop.daily.head(300))})
    unchanged, problem = with_zone_evidence(by_hand, short)
    assert unchanged == by_hand
    assert problem is not None and "zonas" in problem["error"]
