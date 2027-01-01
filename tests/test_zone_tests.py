"""Choice of zones and dates of a test, and reading of its result, on invented shops."""

import datetime as dt
import json

import numpy as np
import pandas as pd
import pytest

from mmm.config import ALL_CHANNELS
from mmm.ingest.schema import DATE, SALES, DataError
from mmm.optimization.zone_tests import (
    SETTLE,
    ZoneTest,
    best_test,
    measure_test,
    propose_tests,
)
from mmm.synthetic.zones import SpendChange, ZoneShop, generate_zones

WEEK = 110
CAPITAL = ["zona_00"]


@pytest.fixture(scope="module")
def past() -> pd.DataFrame:
    shop = generate_zones("base", 7)
    first = shop.weekly[DATE].min() + pd.Timedelta(weeks=WEEK)
    return shop.daily[shop.daily[DATE] < first]


@pytest.fixture(scope="module")
def tests(past: pd.DataFrame) -> list[ZoneTest]:
    return propose_tests(past, "meta_ads", excluded=CAPITAL, expected_roas=3)


def carried_out(test: ZoneTest, multiplier: float = 0.0) -> tuple[ZoneShop, dt.date, dt.date]:
    length = test.weeks + SETTLE
    change = SpendChange("meta_ads", test.changed, multiplier, WEEK, length)
    shop = generate_zones("base", 7, changes=[change])
    start = (shop.weekly[DATE].min() + pd.Timedelta(weeks=WEEK)).date()
    return shop, start, start + dt.timedelta(days=7 * length - 1)


def test_zones_sum_the_wanted_share_and_leave_out_the_excluded(tests: list[ZoneTest]) -> None:
    assert [test.weeks for test in tests] == [4, 6, 8]
    for test in tests:
        assert not set(test.changed) & set(test.compared)
        assert "zona_00" not in [*test.changed, *test.compared]
        # Three tenths of what is left without the capital.
        assert test.share == pytest.approx(0.3 * 0.65, abs=0.04)


def test_dates_are_whole_weeks_outside_campaigns(past: pd.DataFrame) -> None:
    test = propose_tests(past, "meta_ads", after=dt.date(2025, 11, 5), durations=[6])[0]
    assert test.start.weekday() == 0
    assert (test.end - test.start).days + 1 == 7 * (6 + SETTLE)
    # Neither Black Friday nor Christmas, which ends on 5 January.
    assert dt.date(2026, 1, 5) < test.start


def test_the_result_contains_what_the_channel_stopped_selling(tests: list[ZoneTest]) -> None:
    test = tests[-1]
    shop, start, end = carried_out(test)
    plain = generate_zones("base", 7)
    rows = [int(name[-2:]) for name in test.changed]
    weeks = slice(WEEK + SETTLE, WEEK + SETTLE + test.weeks)
    truth = (shop.sold["meta_ads"] - plain.sold["meta_ads"])[rows][:, weeks].sum()
    found = measure_test(shop.daily, "meta_ads", test.changed, start, end, excluded=CAPITAL)
    assert truth < 0
    assert found.change[1] <= truth <= found.change[2]
    assert found.spend == 0
    assert found.weekly["prueba"].sum() == test.weeks + SETTLE
    json.dumps(found.to_dict() | {"start": str(start)}, default=str)

    given = found.experiment()
    national = plain.shop.table["meta_ads_gasto"].iloc[weeks].mean()
    assert given.spend == pytest.approx(national, rel=0.25)
    assert given.spend_change == pytest.approx(-given.spend)
    assert given.sales_change / given.spend_change == pytest.approx(found.roas[0])


def test_nothing_is_found_where_nothing_changed(tests: list[ZoneTest]) -> None:
    shop, start, end = carried_out(tests[0], multiplier=1.0)
    found = measure_test(shop.daily, "meta_ads", tests[0].changed, start, end, excluded=CAPITAL)
    assert found.change[1] < 0 < found.change[2]
    assert np.isnan(found.roas[0])
    assert any("apenas cambió" in note for note in found.notes)
    with pytest.raises(DataError, match="apenas cambió"):
        found.experiment()


def test_a_test_against_the_expected_still_says_that_the_channel_sells_little(
    tests: list[ZoneTest],
) -> None:
    shop, start, end = carried_out(tests[0])
    daily = shop.daily.copy()
    inside = daily["zona"].isin(tests[0].changed) & (daily[DATE] >= pd.Timestamp(start))
    daily.loc[inside, SALES] *= 1.3
    found = measure_test(daily, "meta_ads", tests[0].changed, start, end, excluded=CAPITAL)
    assert found.change[0] > 0
    given = found.experiment()
    assert given.spend_change < 0
    assert given.sales_change == pytest.approx(-0.1 * given.sales_error)


def test_raising_the_rest_counts_as_spend_that_the_changed_zones_did_not_have() -> None:
    plain = generate_zones("base", 7)
    first = plain.weekly[DATE].min() + pd.Timedelta(weeks=WEEK)
    past = plain.daily[plain.daily[DATE] < first]
    test = propose_tests(past, "meta_ads", "subir_y_bajar", durations=[4])[0]
    changes = [
        SpendChange("meta_ads", test.changed, 0.5, WEEK, 5),
        SpendChange("meta_ads", test.compared, 1.5, WEEK, 5),
    ]
    shop = generate_zones("base", 7, changes=changes)
    end = (first + pd.Timedelta(days=34)).date()
    found = measure_test(shop.daily, "meta_ads", test.changed, first.date(), end)
    assert found.spend / found.expected_spend == pytest.approx(1 / 3, abs=0.07)


def test_the_shortest_useful_test_is_preferred(tests: list[ZoneTest]) -> None:
    assert best_test(tests).weeks in (4, 6, 8)
    useful = [test for test in tests if test.useful]
    if useful:
        assert best_test(tests) == useful[0]


def test_missing_data_are_explained(past: pd.DataFrame) -> None:
    few = past[past["zona"].isin(["zona_01", "zona_02"])]
    with pytest.raises(DataError, match="zonas"):
        propose_tests(few, "meta_ads")
    short = past[past[DATE] >= past[DATE].max() - pd.Timedelta(days=70)]
    with pytest.raises(DataError, match="historial"):
        propose_tests(short, "meta_ads")
    start = past[DATE].max().date() - dt.timedelta(days=34)
    with pytest.raises(DataError, match="gasto por zona"):
        measure_test(
            past.drop(columns="meta_ads_gasto"),
            "meta_ads",
            ["zona_01"],
            start,
            past[DATE].max().date(),
        )
    with pytest.raises(DataError, match="final de la prueba"):
        measure_test(past, "meta_ads", ["zona_01"], start, start + dt.timedelta(days=62))


def test_all_the_channels_can_be_switched_off_at_once(past: pd.DataFrame) -> None:
    test = propose_tests(past, ALL_CHANNELS, excluded=CAPITAL, durations=(6,))[0]
    media = [name.removesuffix("_gasto") for name in past if name.endswith("_gasto")]
    length = test.weeks + SETTLE
    off = [SpendChange(name, test.changed, 0.0, WEEK, length) for name in media]
    shop = generate_zones("base", 7, changes=off)
    start = past[DATE].max().date() + dt.timedelta(days=1)
    end = start + dt.timedelta(weeks=length, days=-1)
    found = measure_test(shop.daily, ALL_CHANNELS, test.changed, start, end, excluded=CAPITAL)

    inside = [int(name[-2:]) for name in test.changed]
    weeks = slice(WEEK + SETTLE, WEEK + length)
    plain = generate_zones("base", 7)
    lost = sum(float(plain.sold[name][inside][:, weeks].sum()) for name in media)
    left = sum(float(shop.sold[name][inside][:, weeks].sum()) for name in media)
    assert found.change[1] <= left - lost <= found.change[2]
    assert found.experiment().spend_change == pytest.approx(-found.experiment().spend)


def test_all_the_channels_need_the_spend_of_each_one(past: pd.DataFrame) -> None:
    missing = past.assign(tiktok_gasto=np.nan)
    test = propose_tests(missing, ALL_CHANNELS, excluded=CAPITAL, expected_roas=3.0)[0]
    assert test.relative_error is None
