"""Synthetic shops where discovery ads make people search for the brand.

Unlike the shops of ``generator``, they include two arrows of the influence map: discovery
ads -> brand searches -> Google brand ads and organic visits, and a hidden demand that moves
sales, searches and spend but appears in no column.
"""

from dataclasses import dataclass

import numpy as np
import pandas as pd

from mmm.config import ChannelConfig, ClientConfig, ControlConfig
from mmm.features.calendar import calendar_features
from mmm.features.transforms import Array
from mmm.ingest.schema import DATE, ORGANIC_METRIC, SALES, SPEND, media_column
from mmm.synthetic.generator import L_MAX, ChannelTruth

BASELINE = 70_000.0
SEARCHES = "busquedas_marca"
BRAND, GENERIC = "google_marca", "google_generica"
DISCOVERY = (
    ChannelTruth("meta_ads", 6000, 36_000, 0.5, alpha=0.4),
    ChannelTruth("youtube", 2500, 10_000, 0.6, alpha=None, lam=3.0, k=2.5),
    ChannelTruth("tiktok", 1800, 6_000, 0.7, alpha=0.3),
)
SEARCH = ChannelTruth(GENERIC, 3500, 26_000, 0.4, alpha=0.2)
BRAND_ADS = ChannelTruth(BRAND, 1500, 9_000, 0.6, alpha=0.1)
# Sales that follow brand searches without any ad on them, in money per usual week.
SEARCH_SALES = 16_000.0
SALES_PER_SEARCH = 2.0
NOISE = 5_000.0


@dataclass(frozen=True)
class Variant:
    """What changes from one kind of shop to another.

    ``halo`` is what discovery ads add through searches, as a share of their direct sales.
    ``chases_demand`` is how much Meta's budget follows the hidden demand, from 0 to 1.
    """

    halo: float
    chases_demand: float = 0.0


VARIANTS = {
    "halo": Variant(0.5),
    "halo_chasing": Variant(0.5, chases_demand=0.6),
    "no_halo": Variant(0.0),
}


@dataclass(frozen=True)
class BrandShop:
    """Table of a shop with the true effects of its channels.

    ``total`` is what would be lost without the channel, searches included; ``direct``
    leaves out what arrives through searches. Marginal figures are per extra unit of money.
    """

    table: pd.DataFrame
    config: ClientConfig
    total: dict[str, float]
    direct: dict[str, float]
    marginal_total: dict[str, float]


def generate_brand_shop(variant: str, seed: int, periods: int = 156) -> BrandShop:
    """Create a weekly shop and work out its truth by repeating it without each channel."""
    spec = VARIANTS[variant]
    rng = np.random.default_rng(seed)
    dates = pd.Series(pd.date_range("2023-01-02", periods=periods, freq="W-MON"), name=DATE)
    calendar = calendar_features(dates, "ES", weekly=True)
    angle = 2 * np.pi * dates.dt.day_of_year.to_numpy() / 365.25
    promotion = np.where(rng.random(periods) < 0.12, rng.choice([0.1, 0.2, 0.3], periods), 0.0)
    promotion = np.where(calendar["black_friday"] > 0, 0.3, promotion)
    season = 0.08 * np.sin(angle) + 0.05 * np.cos(2 * angle)

    hidden = np.empty(periods)
    hidden[0] = rng.normal(0, 0.12)
    for t in range(1, periods):
        hidden[t] = 0.8 * hidden[t - 1] + rng.normal(0, 0.12 * 0.6)
    visible = season + 0.45 * calendar["black_friday"] + 0.6 * promotion
    known = BASELINE * (
        1
        + np.linspace(0, 0.12, periods)
        + visible
        - 0.10 * calendar["festivos"]
        + 0.15 * calendar["navidad"]
        + 0.6 * hidden
    )
    own_searches = SEARCH_SALES * (1 + visible) * np.exp(hidden)
    other_visits = 5000 * (1 + season) * rng.lognormal(0, 0.15, periods)

    standard = hidden / 0.12
    spend: dict[str, Array] = {}
    for truth in (*DISCOVERY, SEARCH):
        follows = {"meta_ads": spec.chases_demand, GENERIC: 0.5}.get(truth.name, 0.0)
        signal = np.sqrt(1 - follows**2) * rng.normal(size=periods) + follows * standard
        spend[truth.name] = truth.mean_spend * np.exp(0.45 * signal - 0.45**2 / 2)
    reference = {name: float(values.max()) for name, values in spend.items()}
    # Share of searches where the brand ad is bought: bids and budget change on their own.
    bought = rng.lognormal(-(0.3**2) / 2, 0.3, periods)
    noise = rng.normal(0, NOISE, periods)

    def searches_from(plan: dict[str, Array]) -> tuple[Array, Array]:
        direct = np.sum([t.contribution(plan[t.name], reference[t.name]) for t in DISCOVERY], 0)
        return direct, own_searches + spec.halo * direct

    usual = float(searches_from(spend)[1].mean())

    def brand_spend(searches: Array) -> Array:
        return np.asarray(BRAND_ADS.mean_spend * searches / usual * bought)

    brand_reference = float(brand_spend(searches_from(spend)[1]).max())

    def sales(plan: dict[str, Array], brand: float = 1.0, frozen: Array | None = None) -> Array:
        """Sales under a plan. ``frozen`` keeps the searches as they were."""
        direct, searches = searches_from(plan)
        searches = searches if frozen is None else frozen
        ads = BRAND_ADS.contribution(brand_spend(searches) * brand, brand_reference)
        generic = SEARCH.contribution(plan[GENERIC], reference[GENERIC])
        return np.asarray(known + 1.0 * other_visits + searches + direct + generic + ads + noise)

    seen = searches_from(spend)[1]
    actual = sales(spend)
    total, direct_only, marginal = {}, {}, {}
    for name in spend:
        without = spend | {name: np.zeros(periods)}
        more = spend | {name: spend[name] * 1.01}
        total[name] = float((actual - sales(without)).sum())
        direct_only[name] = float((actual - sales(without, frozen=seen)).sum())
        marginal[name] = float((sales(more) - actual).sum() / (0.01 * spend[name].sum()))
    ads = brand_spend(seen)
    total[BRAND] = direct_only[BRAND] = float((actual - sales(spend, brand=0.0)).sum())
    marginal[BRAND] = float((sales(spend, brand=1.01) - actual).sum() / (0.01 * ads.sum()))

    columns = {media_column(name, SPEND): values for name, values in spend.items()}
    table = pd.DataFrame(
        {
            DATE: dates,
            SALES: actual,
            **columns,
            media_column(BRAND, SPEND): ads,
            media_column("organico", ORGANIC_METRIC): other_visits + 0.6 * seen / SALES_PER_SEARCH,
            # An index, as Google Trends gives, with its own measurement error.
            SEARCHES: seen / seen.max() * 100 * rng.lognormal(0, 0.05, periods),
            "promocion": promotion,
        }
    )
    config = ClientConfig(
        client="sintetico",
        adstock_window=L_MAX,
        seed=seed,
        channels=[
            *(ChannelConfig(name=t.name, adstock=t.kind) for t in DISCOVERY),  # type: ignore[arg-type]
            ChannelConfig(name=GENERIC),
            ChannelConfig(name=BRAND),
        ],
        organic=["organico"],
        controls=[ControlConfig(name="promocion", expected_sign="positive")],
    )
    return BrandShop(pd.concat([table, calendar], axis=1), config, total, direct_only, marginal)
