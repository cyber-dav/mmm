"""Whether comparing zones reads the next euro well, on synthetic shops.

Usage: python notebooks/zone_panel_trial.py read|fit OUTPUT
``read`` only looks at the comparison, in many shops. ``fit`` gives it to the national
calculation, in a few, and looks at the ranges.
"""

import json
import sys
import warnings
from concurrent.futures import ProcessPoolExecutor
from itertools import product
from pathlib import Path

import numpy as np
import pandas as pd
from advice_trial import SAMPLER

from mmm.config import ExperimentConfig
from mmm.evaluation.zone_panel import ZoneReading, read_zones
from mmm.models.pymc_marketing_model import PyMCMarketingMMM
from mmm.synthetic.zones import generate_zones

SCENARIOS = ("base", "hidden_demand", "demand_driven", "unusual_channels")
KINDS = {
    # How different spend is between zones, and how much it follows the zone's own demand.
    "same": (0.02, 0.0),
    "usual": (0.1, 0.0),
    "varied": (0.3, 0.0),
    "follows": (0.3, 0.6),
}


def read(job: tuple[str, int, float, str]) -> list[dict[str, object]]:
    """Reading of one shop."""
    scenario, seed, size, kind = job
    differences, follows = KINDS[kind]
    shop = generate_zones(scenario, seed, size, spend_differences=differences, follows_zone=follows)
    return [
        {
            "scenario": scenario,
            "seed": seed,
            "size": size,
            "kind": kind,
            "channel": found.channel,
            "truth": shop.marginal_roas[found.channel],
            "mean": found.roas_marginal[0],
            "low": found.roas_marginal[1],
            "high": found.roas_marginal[2],
            "movement": found.movement,
            "usable": found.usable,
        }
        for found in read_zones(shop.weekly, [c.name for c in shop.shop.channels])
    ]


def as_experiment(reading: ZoneReading, usual: float) -> ExperimentConfig:
    """What the zones say, as the engine admits it: a change around the usual spend."""
    middle, _, high = reading.roas_marginal
    error = (high - middle) / 1.645
    step = float(np.clip(reading.movement, 0.1, 0.5)) * usual
    return ExperimentConfig(
        channel=reading.channel,
        spend=usual - step,
        spend_change=2 * step,
        sales_change=max(middle, 0.1 * error) * 2 * step,
        sales_error=error * 2 * step,
    )


def fit(job: tuple[str, str, int, str, bool]) -> None:
    """National calculation, with or without what the zones say."""
    output, scenario, seed, kind, zones = job
    target = Path(output) / f"{scenario}-{seed}-{kind}-{'zones' if zones else 'now'}.json"
    if target.is_file():
        return
    warnings.filterwarnings("ignore")
    differences, follows = KINDS[kind]
    shop = generate_zones(scenario, seed, spend_differences=differences, follows_zone=follows)
    config = shop.shop.config
    if zones:
        found = read_zones(shop.weekly, config.channel_names)
        spend = shop.shop.table
        evidence = [
            as_experiment(r, float(spend[f"{r.channel}_gasto"].mean())) for r in found if r.usable
        ]
        config = config.model_copy(update={"experiments": evidence})
    model = PyMCMarketingMMM(config, sampler=SAMPLER).fit(shop.shop.table)
    rows = model.roas()
    rows["real"] = rows["canal"].map(dict(shop.roas))
    rows["marginal_real"] = rows["canal"].map(dict(shop.marginal_roas))
    result = {"roas": rows.to_dict("records"), "quality": model.sampling_quality()}
    target.write_text(json.dumps(result))
    print(target.stem, flush=True)


if __name__ == "__main__":
    if sys.argv[1] == "fit":
        Path(sys.argv[2]).mkdir(parents=True, exist_ok=True)
        fits = product(
            [sys.argv[2]],
            ("hidden_demand", "demand_driven", "base"),
            (811, 812, 813),
            ("usual", "varied"),
            (False, True),
        )
        with ProcessPoolExecutor(4) as pool:
            list(pool.map(fit, fits))
        raise SystemExit
    jobs = list(product(SCENARIOS, range(801, 806), (0.4, 1.0), KINDS))
    with ProcessPoolExecutor(2) as pool:
        table = pd.DataFrame([row for rows in pool.map(read, jobs) for row in rows])
    table.to_csv(sys.argv[2], index=False)
    table["inside"] = table["truth"].between(table["low"], table["high"])
    table["bias"] = table["mean"] - table["truth"]
    table["half"] = (table["high"] - table["low"]) / 2
    columns = ["truth", "bias", "half", "inside", "usable", "movement"]
    print(table.groupby(["kind", "size", "channel"])[columns].mean().round(2).to_string())
    good = table[table["usable"]]
    print(good.groupby("kind")["inside"].agg(["mean", "size"]), np.round(good["bias"].mean(), 2))
