"""Does giving two readings measure Meta and Google better than one?

Usage: python notebooks/dag_two_readings.py OUTPUT_FOLDER [PRIORS [READING...]]
The published results used ``roas_wide``, the priors of that moment.
Adds one file per finished fit, so it can be interrupted and resumed.

Readings, fixed before looking at any result:
- current:   brand and generic Google in one channel, organic visits as a factor.
- split:     brand and generic Google apart, the rest as in ``current``.
- discovery: for Meta, YouTube and TikTok. No brand ads, organic visits or searches.
- search:    for Google. As ``split``, plus brand searches as a factor.
Each channel is compared with its total effect, what would be lost without it. Limits are
those of ``mmm.evaluation.recovery``: 30 % per channel and truth inside the 90 % range.
"""

import json
import sys
import warnings
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from pathlib import Path

import pandas as pd

from mmm.config import ChannelConfig, ClientConfig, ControlConfig
from mmm.ingest.schema import SPEND, media_column
from mmm.models.base import interval
from mmm.models.pymc_marketing_model import PyMCMarketingMMM, SamplerSettings
from mmm.synthetic.brand_search import (
    BRAND,
    GENERIC,
    SEARCHES,
    VARIANTS,
    BrandShop,
    generate_brand_shop,
)

SEEDS = (301, 302, 303)
READINGS = ("current", "split", "discovery", "search")
JOBS = [(v, seed, reading) for seed in SEEDS for v in VARIANTS for reading in READINGS]
SAMPLER = replace(SamplerSettings(), cores=1)
GOOGLE = "google_ads"
PRIORS = sys.argv[2] if len(sys.argv) > 2 else "roas_wide"


def reading_of(shop: BrandShop, reading: str) -> tuple[pd.DataFrame, ClientConfig]:
    """Table and configuration of one reading."""
    config, table = shop.config, shop.table
    kept = [channel for channel in config.channels if channel.name not in (BRAND, GENERIC)]
    if reading == "current":
        spend = table[media_column(BRAND, SPEND)] + table[media_column(GENERIC, SPEND)]
        table = table.assign(**{media_column(GOOGLE, SPEND): spend})
        return table, config.model_copy(update={"channels": [*kept, ChannelConfig(name=GOOGLE)]})
    if reading == "discovery":
        channels = [*kept, ChannelConfig(name=GENERIC)]
        return table, config.model_copy(update={"channels": channels, "organic": []})
    if reading == "search":
        controls = [*config.controls, ControlConfig(name=SEARCHES, expected_sign="positive")]
        return table, config.model_copy(update={"controls": controls})
    return table, config


def run(job: tuple[str, int, str]) -> None:
    """Fit one reading of one shop and compare it with the truth."""
    warnings.filterwarnings("ignore")
    variant, seed, reading = job
    path = Path(sys.argv[1]) / f"{variant}-{seed}-{reading}.json"
    if path.exists():
        return
    shop = generate_brand_shop(variant, seed)
    table, config = reading_of(shop, reading)
    model = PyMCMarketingMMM(config, PRIORS, SAMPLER).fit(table)
    draws = model.media_draws().sum(axis=1)
    _, marginal = model.roas_draws()
    rows = []
    for j, name in enumerate(config.channel_names):
        parts = [BRAND, GENERIC] if name == GOOGLE else [name]
        spend = {part: float(table[media_column(part, SPEND)].sum()) for part in parts}
        real = sum(shop.total[part] for part in parts)
        slope = sum(shop.marginal_total[p] * spend[p] for p in parts) / sum(spend.values())
        mean, low, high = interval(draws[:, j])
        slope_mean, slope_low, slope_high = interval(marginal[:, j])
        rows.append(
            {
                "channel": name,
                "share": real / float(table["ventas"].sum()),
                "real_roas": real / sum(spend.values()),
                "direct": sum(shop.direct[part] for part in parts) / real,
                "error": mean / real - 1,
                "inside": bool(low <= real <= high),
                "real_marginal": slope,
                "marginal": slope_mean,
                "marginal_error": slope_mean / slope - 1,
                "marginal_inside": bool(slope_low <= slope <= slope_high),
            }
        )
    head = {"variant": variant, "seed": seed, "reading": reading}
    result = head | {"quality": model.sampling_quality(), "rows": rows}
    path.write_text(json.dumps(result, indent=1), encoding="utf-8")


if __name__ == "__main__":
    Path(sys.argv[1]).mkdir(parents=True, exist_ok=True)
    with ProcessPoolExecutor(4) as pool:
        list(pool.map(run, [job for job in JOBS if job[2] in (sys.argv[3:] or READINGS)]))
