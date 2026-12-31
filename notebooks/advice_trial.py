"""Whether the advice on the total budget is right, on new synthetic shops.

Usage: python notebooks/advice_trial.py fit|judge FOLDER
``fit`` saves two models per shop, without and with the shared demand factor, and can be
resumed. ``judge`` compares the advice with the truth, for several margins.
"""

import sys
import time
import warnings
from concurrent.futures import ProcessPoolExecutor
from functools import partial
from pathlib import Path

import pandas as pd

from mmm.evaluation.checks import weak_channels
from mmm.features.transforms import hill
from mmm.models.pymc_marketing_model import PyMCMarketingMMM, SamplerSettings
from mmm.optimization.budget import unproven, usual_plan
from mmm.optimization.profit import next_euro
from mmm.optimization.total import total_budget
from mmm.synthetic import SyntheticData, generate

SEEDS = (601, 602, 603)
SCENARIOS = (
    "hidden_demand",
    "demand_driven",
    "meta_drives_search",
    "correlated",
    "base",
    "unusual_channels",
    "s_curve",
)
WAYS = (False, True)
SAMPLER = SamplerSettings(chains=2, cores=1, tune=1000)
JOBS = [(s, n, shared) for n in SEEDS for s in SCENARIOS for shared in (False, True)]


def name(scenario: str, seed: int, shared: bool) -> str:
    """Folder of a fitted model."""
    return f"{scenario}-{seed}-{'shared' if shared else 'now'}"


def fit(folder: Path, job: tuple[str, int, bool]) -> None:
    """Fit one model, unless it is already there."""
    target = folder / name(*job)
    if (target / "model.json").is_file():
        return
    warnings.filterwarnings("ignore")
    start = time.time()
    scenario, seed, shared = job
    shop = generate(scenario, seed)
    config = shop.config.model_copy(update={"shared_demand": shared})
    PyMCMarketingMMM(config, sampler=SAMPLER).fit(shop.table).save(target)
    print(name(*job), round(time.time() - start), flush=True)


def true_profit(shop: SyntheticData, plan: pd.Series, margin: float) -> float:
    """What a constant plan really earns per period."""
    sales = sum(
        c.effect * float(hill(plan[c.name] / shop.max_spend[c.name], c.kappa, c.slope))
        for c in shop.channels
    )
    return margin * sales - float(plan.sum())


def judge(folder: Path) -> pd.DataFrame:
    """Compare the advice with what would really happen."""
    rows = []
    for seed in SEEDS:
        for scenario in SCENARIOS:
            if not all((folder / name(scenario, seed, s) / "model.json").is_file() for s in WAYS):
                continue
            shop = generate(scenario, seed)
            now, shared = (
                PyMCMarketingMMM.load(folder / name(scenario, seed, s)) for s in (False, True)
            )
            usual = usual_plan(now)
            held = {*unproven(shop.config), *weak_channels(now)}
            for margin in (0.3, 0.4, 0.5, 0.7):
                for label, models in {
                    "now": [now],
                    "shared": [shared],
                    "both": [now, shared],
                }.items():
                    found = total_budget(models, margin, held=held)
                    truth = [true_profit(shop, plan, margin) for _, plan in found.plans.iterrows()]
                    usual_truth = true_profit(shop, usual, margin)
                    gain, step = None, None
                    if found.best is not None:
                        levels = found.levels["gasto"]
                        chosen = int((levels - found.best).abs().argmin())
                        gain = truth[chosen] - usual_truth
                        # A first step of at most a fifth of the way that was advised.
                        near = usual + (found.plans.iloc[chosen] - usual) * min(
                            1, 0.2 / abs(found.best / found.usual - 1)
                        )
                        step = true_profit(shop, near, margin) - usual_truth
                    best = found.levels["nivel"].iloc[int(pd.Series(truth).argmax())]
                    rows.append(
                        (
                            scenario,
                            seed,
                            margin,
                            label,
                            found.verdict,
                            gain,
                            step,
                            best,
                            None if found.best is None else found.best / found.usual,
                        )
                    )
    names = ["scenario", "seed", "margin", "way", "verdict", "gain", "step", "true_best", "best"]
    return pd.DataFrame(rows, columns=names)


def judge_euro(folder: Path) -> pd.DataFrame:
    """Compare the reading of the next euro with the truth."""
    rows = []
    for seed in SEEDS:
        for scenario in SCENARIOS:
            if not all((folder / name(scenario, seed, s) / "model.json").is_file() for s in WAYS):
                continue
            shop = generate(scenario, seed)
            now, shared = (
                PyMCMarketingMMM.load(folder / name(scenario, seed, s)) for s in (False, True)
            )
            for way, models in {"now": [now], "shared": [shared], "both": [now, shared]}.items():
                for margin in (0.3, 0.4, 0.5, 0.7):
                    for _, row in next_euro(models, margin).iterrows():
                        real = shop.marginal_roas[row["canal"]] > 1 / margin
                        rows.append(
                            (scenario, seed, margin, way, row["canal"], row["resultado"], real)
                        )
    names = ["scenario", "seed", "margin", "way", "channel", "result", "earns"]
    return pd.DataFrame(rows, columns=names)


if __name__ == "__main__":
    stage, output = sys.argv[1], Path(sys.argv[2])
    output.mkdir(parents=True, exist_ok=True)
    if stage == "fit":
        with ProcessPoolExecutor(4) as pool:
            list(pool.map(partial(fit, output), JOBS))
    else:
        judge(output).to_csv(output / "total.csv", index=False)
        judge_euro(output).to_csv(output / "euro.csv", index=False)
