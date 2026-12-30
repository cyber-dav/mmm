"""Check whether the ROAS prior drags down shops whose true ROAS is high.

Usage: python notebooks/phase3_high_roas_check.py OUTPUT.csv
Dividing the spend by a factor multiplies every true ROAS by it and changes nothing else.
"""

import sys
import warnings
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import pandas as pd

from mmm.ingest.schema import SPEND, media_column
from mmm.models.base import interval
from mmm.models.pymc_marketing_model import PyMCMarketingMMM, SamplerSettings
from mmm.synthetic import generate

JOBS = [
    (name, scenario, seed, factor)
    for seed in (11, 12)
    for scenario in ("base", "two_years")
    for factor in (1, 6)
    for name in ("roas_free_shape", "roas_wide")
]


def run(job: tuple[str, str, int, int]) -> pd.DataFrame:
    """Fit one shop and compare every channel with the truth."""
    warnings.filterwarnings("ignore")
    name, scenario, seed, factor = job
    shop = generate(scenario, seed)
    spend = [media_column(channel, SPEND) for channel in shop.config.channel_names]
    table = shop.table.assign(**{column: shop.table[column] / factor for column in spend})
    sampler = SamplerSettings(cores=1, draws=500, tune=800, target_accept=0.95)
    model = PyMCMarketingMMM(shop.config, name, sampler).fit(table)
    average, marginal = model.roas_draws()
    rows = []
    for j, channel in enumerate(model.channels):
        row = {"priors": name, "scenario": scenario, "seed": seed, "factor": factor}
        row |= {"channel": channel}
        for metric, draws, truth in (
            ("roas", average, shop.roas),
            ("marginal", marginal, shop.marginal_roas),
        ):
            mean, low, high = interval(draws[:, j])
            row |= {metric: mean, f"{metric}_low": low, f"{metric}_high": high}
            row[f"{metric}_true"] = truth[channel] * factor
        rows.append(row)
    return pd.DataFrame(rows)


if __name__ == "__main__":
    with ProcessPoolExecutor(4) as pool:
        pd.concat(pool.map(run, JOBS)).to_csv(Path(sys.argv[1]), index=False)
