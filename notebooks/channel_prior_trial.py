"""Trial of a different starting ROAS for each channel, against the approved priors.

Usage: python notebooks/channel_prior_trial.py dev|final OUTPUT_FOLDER
Candidates are chosen with the ``dev`` shops; the ``final`` ones are only used to judge.
``by_channel_capped`` was adopted afterwards as ``roas_by_channel``, so it is read from the
model. Adds one file per finished job, so it can be interrupted and resumed.
"""

import json
import sys
import warnings
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from pathlib import Path

import numpy as np
import pandas as pd

from mmm.config import ClientConfig
from mmm.evaluation.recovery import recovery, recovery_failures
from mmm.ingest.schema import SPEND, media_column
from mmm.models.base import interval
from mmm.models.priors import PRIOR_SETS, PriorSet
from mmm.models.pymc_marketing_model import PyMCMarketingMMM, SamplerSettings
from mmm.synthetic import SyntheticData, generate

HIGH_ROAS = "high_roas"
FACTOR = 6
NEW = ("hidden_demand", "brand_search", "meta_drives_search", "unusual_channels", HIGH_ROAS)
OLD = ("base", "two_years", "correlated", "demand_driven", "useless_channel", "s_curve")
STAGES = {
    "dev": (
        (201, 202),
        ("demand_driven", "s_curve", "hidden_demand", "meta_drives_search", *NEW[3:]),
        ("roas_wide", "by_channel", "by_channel_capped"),
    ),
    "final": ((301, 302, 303), (*OLD, *NEW), ("roas_wide", "by_channel_capped")),
}


def by_channel(table: pd.DataFrame, config: ClientConfig) -> PriorSet:
    """The adopted set without its limit on media."""
    return replace(PRIOR_SETS["roas_by_channel"](table, config), limit_media=False)


def shop_for(scenario: str, seed: int) -> SyntheticData:
    """Synthetic shop; ``high_roas`` is the good one with every true ROAS times six."""
    if scenario != HIGH_ROAS:
        return generate(scenario, seed)
    shop = generate("base", seed)
    spend = [media_column(name, SPEND) for name in shop.config.channel_names]
    return replace(
        shop,
        scenario=scenario,
        table=shop.table.assign(**{column: shop.table[column] / FACTOR for column in spend}),
        max_spend={name: value / FACTOR for name, value in shop.max_spend.items()},
        roas={name: value * FACTOR for name, value in shop.roas.items()},
        marginal_roas={name: value * FACTOR for name, value in shop.marginal_roas.items()},
    )


def run(job: tuple[str, str, int]) -> None:
    """Fit one shop and write what happened."""
    warnings.filterwarnings("ignore")
    name, scenario, seed = job
    path = Path(sys.argv[2]) / f"{scenario}-{seed}-{name}.json"
    if path.exists():
        return
    PRIOR_SETS["by_channel"] = by_channel
    PRIOR_SETS["by_channel_capped"] = PRIOR_SETS["roas_by_channel"]
    shop = shop_for(scenario, seed)
    sampler = replace(SamplerSettings(), cores=1)
    model = PyMCMarketingMMM(shop.config, name, sampler).fit(shop.table)
    result = recovery(model, shop)
    average, _ = model.roas_draws()
    result["roas_real"] = [shop.roas[name] for name in model.channels]
    result["roas"], result["roas_minimo"], result["roas_maximo"] = zip(
        *(interval(column) for column in average.T), strict=True
    )
    result["roas_mediana"] = np.median(average, axis=0)
    head = {"priors": name, "scenario": scenario, "seed": seed}
    head |= {"quality": model.sampling_quality(), "failures": recovery_failures(result)}
    rows = json.loads(result.to_json(orient="records"))
    path.write_text(json.dumps(head | {"rows": rows}, ensure_ascii=False, indent=1), "utf-8")


if __name__ == "__main__":
    seeds, scenarios, names = STAGES[sys.argv[1]]
    Path(sys.argv[2]).mkdir(parents=True, exist_ok=True)
    jobs = [(name, scenario, seed) for seed in seeds for scenario in scenarios for name in names]
    with ProcessPoolExecutor(4) as pool:
        list(pool.map(run, jobs))
