"""Check on synthetic shops whether recommended budgets really sell more.

Usage: python notebooks/phase5_allocation_check.py OUTPUT_FOLDER
"""

import json
import sys
import warnings
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd

from mmm.features.transforms import Array
from mmm.models.base import BaseMMM
from mmm.models.pymc_marketing_model import PyMCMarketingMMM, SamplerSettings
from mmm.optimization.budget import optimize, usual_plan
from mmm.synthetic import SyntheticData, generate
from mmm.synthetic.generator import L_MAX

SEEDS = (301, 302, 303)
SCENARIOS = ("base", "two_years", "correlated", "demand_driven", "useless_channel", "s_curve")


class Truth:
    """The real shop, with the methods that the optimizer needs."""

    def __init__(self, shop: SyntheticData, spend: pd.DataFrame) -> None:
        self.shop, self.spend = shop, spend

    def training_spend(self) -> pd.DataFrame:
        """Same spend as the model saw."""
        return self.spend

    def steady_draws(self, spend: Array) -> Array:
        """Real sales, as a single draw."""
        out = np.zeros((1, *spend.shape))
        for j, channel in enumerate(self.shop.channels):
            for i, amount in enumerate(spend[:, j]):
                steady = np.full(L_MAX, amount)
                real = channel.contribution(steady, self.shop.max_spend[channel.name])
                out[0, i, j] = real[-1]
        return out


def run(job: tuple[str, int]) -> None:
    """Fit a shop, optimize its usual budget and look at what really happens."""
    warnings.filterwarnings("ignore")
    scenario, seed = job
    path = Path(sys.argv[1]) / f"{scenario}-{seed}.json"
    if path.exists():
        return
    shop = generate(scenario, seed)
    sampler = SamplerSettings(cores=1, draws=500, tune=800, target_accept=0.95)
    model = PyMCMarketingMMM(shop.config, sampler=sampler).fit(shop.table)
    truth: BaseMMM = Truth(shop, model.training_spend())  # type: ignore[assignment]
    budget = float(usual_plan(model).sum())
    advice, best = optimize(model, budget), optimize(truth, budget)
    plan = advice.channels["gasto_nuevo"].to_numpy(dtype=float)
    usual = advice.channels["gasto_actual"].to_numpy(dtype=float)
    ideal = best.channels["gasto_nuevo"].to_numpy(dtype=float)
    real = truth.steady_draws(np.stack([usual, plan, ideal]))[0].sum(axis=1)
    row = {
        "scenario": scenario,
        "seed": seed,
        "verdict": advice.verdict,
        "probability": advice.probability,
        "gain": advice.gain,
        "real_gain": real[1] - real[0],
        "best_gain": real[2] - real[0],
        "usual_media_sales": real[0],
        "usual": usual.tolist(),
        "plan": plan.tolist(),
        "ideal": ideal.tolist(),
    }
    path.write_text(json.dumps(row, indent=1), "utf-8")


if __name__ == "__main__":
    Path(sys.argv[1]).mkdir(parents=True, exist_ok=True)
    with ProcessPoolExecutor(4) as pool:
        list(pool.map(run, [(name, seed) for seed in SEEDS for name in SCENARIOS]))
