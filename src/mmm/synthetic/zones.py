"""Synthetic shops with their sales and spend split by zone, to examine tests and models."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from mmm.features.transforms import Array
from mmm.ingest.schema import DATE, SALES, SPEND, ZONE, media_column
from mmm.synthetic.generator import ORDER_VALUE, SyntheticData, generate

ZONES = 20
# The capital sells a third of the total, and each of the others a bit less than the previous.
CAPITAL_SHARE = 0.35
WEEKDAY = np.array([1.05, 1.0, 1.0, 1.0, 1.1, 0.95, 0.9])


@dataclass(frozen=True)
class SpendChange:
    """Spend of one channel multiplied in some zones during some weeks."""

    channel: str
    zones: Sequence[str]
    multiplier: float
    first_week: int
    weeks: int


@dataclass(frozen=True)
class ZoneShop:
    """A shop by zone together with its truth.

    Attributes:
        shop: National shop it comes from. Its ``table`` is the sum of the zones.
        daily: One row per day and zone: ``fecha``, ``zona``, ``ventas`` and spend by channel.
        weekly: The same by week.
        sold: Sales that each channel really caused, by week and zone.
        roas: Average ROAS of each channel.
        marginal_roas: Sales of an extra euro of each channel.
    """

    shop: SyntheticData
    daily: pd.DataFrame
    weekly: pd.DataFrame
    sold: Mapping[str, Array] = field(default_factory=dict)
    roas: Mapping[str, float] = field(default_factory=dict)
    marginal_roas: Mapping[str, float] = field(default_factory=dict)


def zone_shares(count: int = ZONES) -> Array:
    """Share of each zone in sales, the capital first."""
    rest = 1 / np.arange(1, count) ** 0.8
    return np.concatenate([[CAPITAL_SHARE], (1 - CAPITAL_SHARE) * rest / rest.sum()])


def generate_zones(
    scenario: str = "base",
    seed: int = 42,
    size: float = 1.0,
    spend_differences: float = 0.1,
    zone_noise: float = 0.05,
    response_differences: float = 0.2,
    changes: Sequence[SpendChange] = (),
    follows_zone: float = 0.0,
) -> ZoneShop:
    """Split a synthetic shop by zone.

    Args:
        scenario: Shop of ``generate``.
        seed: Seed of the shop and of the split.
        size: Multiplies sales and spend. With 1 the shop takes about 2,500 orders a week.
        spend_differences: How much each zone's spend goes its own way, in logarithms. Near
            zero when the platform decides, since it follows the people of each zone.
        zone_noise: Ups and downs of each zone that no data explain, apart from chance.
        response_differences: How differently each zone responds to the same advertising.
        changes: Tests made on the spend.
        follows_zone: How closely the spend of a zone follows its own demand, from 0 to 1.
    """
    shop = generate(scenario, seed)
    rng = np.random.default_rng([seed, 11])
    shares = zone_shares()
    names = [f"zona_{i:02d}" for i in range(len(shares))]
    weeks, count = len(shop.table), len(shares)
    media = [c.name for c in shop.channels]
    base = shop.contributions.drop(columns=[DATE, *media]).sum(axis=1).to_numpy(dtype=float)
    local = _drift(rng, count, weeks, zone_noise)
    expected = shares[:, None] * base * np.exp(local)
    pull = follows_zone * spend_differences / max(zone_noise, 1e-9) * local
    weekly: dict[str, Array] = {}
    sold, roas, marginal = {}, {}, {}
    for channel in shop.channels:
        national = shop.table[media_column(channel.name, SPEND)].to_numpy(dtype=float)
        free = np.sqrt(1 - follows_zone**2) * _drift(rng, count, weeks, spend_differences)
        own = np.exp(free + pull)
        own *= np.exp(rng.normal(0, spend_differences, (count, 1)))
        split = shares[:, None] * own
        spend = national * split / split.sum(axis=0)
        for change in changes:
            if change.channel == channel.name:
                rows = [names.index(zone) for zone in change.zones]
                period = slice(change.first_week, change.first_week + change.weeks)
                spend[rows, period] *= change.multiplier
        response = np.exp(rng.normal(0, response_differences, count))
        response /= (response * shares).sum()
        reference = shop.max_spend[channel.name]

        def sales(money: Array, truth=channel, weight=response, top=reference) -> Array:  # type: ignore[no-untyped-def]
            each = [truth.contribution(m / s, top) * s for m, s in zip(money, shares, strict=True)]
            return np.asarray(np.array(each) * weight[:, None], dtype=float)

        sold[channel.name] = sales(spend)
        roas[channel.name] = float(sold[channel.name].sum() / spend.sum())
        extra = sales(spend * 1.01).sum() - sold[channel.name].sum()
        marginal[channel.name] = float(extra / (0.01 * spend.sum()))
        expected = expected + sold[channel.name]
        weekly[media_column(channel.name, SPEND)] = spend * size

    orders = np.maximum(expected, 0) * size / ORDER_VALUE
    parts = np.exp(rng.normal(0, 0.08, (count, weeks, 7))) * WEEKDAY
    parts /= parts.sum(axis=2, keepdims=True)
    # The average order also varies from one person to another, a bit over its own value.
    daily_orders = rng.poisson(orders[:, :, None] * parts)
    spread = rng.normal(0, 1, daily_orders.shape) * np.sqrt(daily_orders) * 0.8 * ORDER_VALUE
    daily_sales = np.maximum(daily_orders * ORDER_VALUE + spread, 0)

    monday = shop.table[DATE].to_numpy()
    days = (monday[:, None] + np.arange(7).astype("timedelta64[D]")).ravel()
    daily = pd.DataFrame({DATE: np.tile(days, count), ZONE: np.repeat(names, weeks * 7)})
    daily[SALES] = daily_sales.ravel()
    table = pd.DataFrame({DATE: np.tile(monday, count), ZONE: np.repeat(names, weeks)})
    table[SALES] = daily_sales.sum(axis=2).ravel()
    for column, values in weekly.items():
        daily[column] = np.repeat(values.ravel() / 7, 7)
        table[column] = values.ravel()
    national_table = shop.table.copy()
    totals = table.groupby(DATE)[[SALES, *weekly]].sum()
    national_table[list(totals.columns)] = totals.to_numpy()
    sold = {channel: values * size for channel, values in sold.items()}
    return ZoneShop(
        shop=SyntheticData(**{**vars(shop), "table": national_table}),
        daily=daily,
        weekly=table,
        sold=sold,
        roas=roas,
        marginal_roas=marginal,
    )


def _drift(rng: np.random.Generator, count: int, weeks: int, deviation: float) -> Array:
    """Ups and downs that last some weeks, different in each zone."""
    shocks = rng.normal(0, 1, (count, weeks))
    out = np.empty((count, weeks))
    out[:, 0] = shocks[:, 0]
    for t in range(1, weeks):
        out[:, t] = 0.6 * out[:, t - 1] + 0.8 * shocks[:, t]
    return np.asarray(out * deviation, dtype=float)
