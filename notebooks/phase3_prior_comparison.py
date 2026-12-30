"""Compare prior sets on synthetic shops, before choosing one.

Usage: python notebooks/phase3_prior_comparison.py OUTPUT.csv
Adds one row per channel and fit, and skips fits already in the file.
"""

import sys
import warnings
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path

import arviz as az
import pandas as pd

from mmm.ingest.schema import SALES, SPEND, media_column
from mmm.models.base import interval
from mmm.models.pymc_marketing_model import PyMCMarketingMMM, SamplerSettings
from mmm.synthetic import generate

SCENARIOS = ("base", "two_years", "correlated", "demand_driven", "useless_channel", "s_curve")
SETS = ("generic", "roas_lognormal", "roas_halfnormal", "roas_free_shape")
SEEDS = (1, 2, 3)
# The library defaults were already ruled out in phase 1 and are very slow to fit.
JOBS = [(name, scenario, seed) for seed in SEEDS for scenario in SCENARIOS for name in SETS]


def run(job: tuple[str, str, int]) -> pd.DataFrame:
    """Fit one shop and compare every channel with the truth."""
    warnings.filterwarnings("ignore")
    name, scenario, seed = job
    shop = generate(scenario, seed)
    sampler = SamplerSettings(chains=4, cores=1, draws=500, tune=800, target_accept=0.95)
    model = PyMCMarketingMMM(shop.config, name, sampler).fit(shop.table)
    posterior = model.idata["posterior"].to_dataset()
    names = [v for v in posterior.data_vars if v.startswith(("adstock_", "saturation_", "gamma_"))]
    names += ["intercept_contribution", "y_sigma"]
    quality = {
        "divergences": int(model.idata["sample_stats"]["diverging"].sum()),
        "rhat": float(max(az.rhat(posterior[names]).max().to_array())),
        "ess": float(min(az.ess(posterior[names]).min().to_array())),
    }
    average, marginal = model.roas_draws()
    rows = []
    for j, channel in enumerate(model.channels):
        row = {"priors": name, "scenario": scenario, "seed": seed, "channel": channel} | quality
        for metric, draws, truth in (
            ("roas", average, shop.roas),
            ("marginal", marginal, shop.marginal_roas),
        ):
            mean, low, high = interval(draws[:, j])
            row |= {
                metric: mean,
                f"{metric}_low": low,
                f"{metric}_high": high,
                f"{metric}_true": truth[channel],
            }
        totals = {
            "spend": float(shop.table[media_column(channel, SPEND)].sum()),
            "sales": float(shop.table[SALES].sum()),
        }
        rows.append(row | totals)
    return pd.DataFrame(rows)


def main() -> None:
    """Run the pending fits, four at a time."""
    path = Path(sys.argv[1])
    done: set[tuple[str, str, int]] = set()
    if path.exists():
        old = pd.read_csv(path)
        done = set(zip(old["priors"], old["scenario"], old["seed"], strict=True))
    pending = [job for job in JOBS if job not in done]
    with ProcessPoolExecutor(4) as pool:
        for future in as_completed([pool.submit(run, job) for job in pending]):
            future.result().to_csv(path, mode="a", header=not path.exists(), index=False)
            print(len(pending), future.result().iloc[0, :6].tolist(), flush=True)


if __name__ == "__main__":
    main()
