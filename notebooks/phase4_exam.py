"""Exam of the final model on synthetic shops never used to choose anything.

Usage: python notebooks/phase4_exam.py OUTPUT_FOLDER
Adds one file per finished job, so it can be interrupted and resumed.
"""

import json
import sys
import warnings
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from pathlib import Path

import numpy as np

from mmm.config import ClientConfig, ExperimentConfig
from mmm.evaluation.backtest import backtest
from mmm.evaluation.checks import fit_check
from mmm.evaluation.recovery import recovery, recovery_failures
from mmm.evaluation.sensitivity import sensitivity, sensitivity_check
from mmm.ingest.schema import SPEND, media_column
from mmm.models.pymc_marketing_model import PyMCMarketingMMM, SamplerSettings
from mmm.synthetic import SyntheticData, generate
from mmm.synthetic.generator import L_MAX

SEEDS = (101, 102, 103)
RECOVERY = ("base", "two_years", "correlated", "demand_driven", "useless_channel", "s_curve")
JOBS = [("recovery", name, seed) for seed in SEEDS for name in RECOVERY]
JOBS += [("backtest", name, 101) for name in ("base", "two_years")]
JOBS += [("sensitivity", name, 101) for name in ("base", "correlated")]
JOBS += [("experiment", name, seed) for seed in SEEDS for name in ("demand_driven", "s_curve")]
SAMPLER = replace(SamplerSettings(), cores=1)


def with_experiments(shop: SyntheticData) -> ClientConfig:
    """Switch off Meta and Google in turn, measuring the loss with a 15 % error."""
    rng = np.random.default_rng(shop.seed)
    experiments = []
    for truth in shop.channels[:2]:
        spend = float(shop.table[media_column(truth.name, SPEND)].mean())
        steady = np.full(L_MAX, spend)
        lost = float(truth.contribution(steady, shop.max_spend[truth.name])[-1])
        experiments.append(
            ExperimentConfig(
                channel=truth.name,
                spend=spend,
                spend_change=-spend,
                sales_change=-lost * rng.normal(1, 0.15),
                sales_error=lost * 0.15,
            )
        )
    return shop.config.model_copy(update={"experiments": experiments})


def run(job: tuple[str, str, int]) -> None:
    """Fit one shop and write what happened."""
    warnings.filterwarnings("ignore")
    kind, scenario, seed = job
    path = Path(sys.argv[1]) / f"{kind}-{scenario}-{seed}.json"
    if path.exists():
        return
    shop = generate(scenario, seed)
    head: dict[str, object] = {"kind": kind, "scenario": scenario, "seed": seed}
    if kind == "backtest":
        result = backtest(lambda: PyMCMarketingMMM(shop.config, sampler=SAMPLER), shop.table, 13, 3)
    elif kind == "sensitivity":
        model = PyMCMarketingMMM(shop.config, sampler=SAMPLER).fit(shop.table)
        result = sensitivity(
            lambda config: PyMCMarketingMMM(config, sampler=SAMPLER),
            shop.config,
            shop.table,
            model,
        )
        head |= {"verdict": sensitivity_check(result).message}
    else:
        config = with_experiments(shop) if kind == "experiment" else shop.config
        model = PyMCMarketingMMM(config, sampler=SAMPLER).fit(shop.table)
        result = recovery(model, shop)
        head |= {"quality": model.sampling_quality(), "failures": recovery_failures(result)}
        head |= {"fit": fit_check(model, shop.table).message}
    rows = json.loads(result.to_json(orient="records", date_format="iso"))
    path.write_text(json.dumps(head | {"rows": rows}, ensure_ascii=False, indent=1), "utf-8")


if __name__ == "__main__":
    Path(sys.argv[1]).mkdir(parents=True, exist_ok=True)
    with ProcessPoolExecutor(4) as pool:
        list(pool.map(run, JOBS))
