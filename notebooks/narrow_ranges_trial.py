"""What makes the ROAS ranges narrower without losing the truth.

Usage: python notebooks/narrow_ranges_trial.py dev|final OUTPUT_FOLDER
Every variant starts from the model with a starting ROAS per channel and a media cap.
Variants are chosen with the ``dev`` shops; the ``final`` ones are only used to judge.
Adds one file per finished job, so it can be interrupted and resumed.
"""

import json
import sys
import time
import warnings
import zlib
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from functools import partial
from pathlib import Path

import numpy as np
from pymc_marketing.mmm import SoftPlusHSGP

from mmm.config import ControlConfig, ExperimentConfig
from mmm.features.transforms import Array, hill
from mmm.ingest.schema import SALES, SPEND, media_column
from mmm.models import pymc_marketing_model as engine_module
from mmm.models.base import interval
from mmm.models.media_cap import CappedMMM
from mmm.models.pymc_marketing_model import PyMCMarketingMMM, SamplerSettings
from mmm.optimization.budget import Comparison, optimize, unproven, usual_plan
from mmm.synthetic import SyntheticData, generate
from mmm.synthetic.generator import _persistent

LEVELS = (0.5, 0.8, 0.9)
# Parts joined with "+":
# - moving: baseline that drifts over the weeks.
# - testN: experiments on the N channels with most spend, switching them off.
# - swingN: the same, with half of the zones spending 50 % less and the rest 50 % more.
# - bothN: one of each.
# - pauses: spend set in advance during the last half year, whatever the demand.
# - common: the ups and downs that all the channels share, as a factor.
# - searches: an index that follows demand, as a factor.
DEV = ((401, 402), ("hidden_demand", "demand_driven", "base", "unusual_channels"))
# Not every variant ran on every shop: those clearly behind were dropped to save hours.
# "moving" gave the same error with divergences, "test1" only helps the channel tested, and
# "searches" and "swing4" added little to "common" and "swing2".
STAGES = {
    "dev": (*DEV, ("now", "common", "test2", "swing2")),
    "final": (
        (501, 502, 503),
        (
            "hidden_demand",
            "demand_driven",
            "meta_drives_search",
            "correlated",
            "base",
            "unusual_channels",
            "s_curve",
        ),
        ("now", "common", "common+test2", "common+swing2", "test2", "both2"),
    ),
    "brand": ((501, 502, 503, 504), ("meta_drives_search", "brand_search"), ("now",)),
    "dev2": (*DEV, ("common+test2", "common+swing2", "common+both2", "common+pauses+both2")),
}
TEST_ERROR = 0.2
# Shorter than the real one, which only makes the ends of the ranges a little less exact.
SAMPLER = SamplerSettings(chains=2, cores=1, tune=1000)


def moving_baseline(table_length: int) -> SoftPlusHSGP:
    """Baseline that drifts over weeks, usually by less than a fifth."""
    return SoftPlusHSGP.parameterize_from_data(
        X=np.arange(table_length), dims="date", ls_lower=4, ls_upper=26, eta_upper=0.3
    )


def with_tests(shop: SyntheticData, count: int, kind: str) -> list[ExperimentConfig]:
    """Experiments on the biggest channels, in turn.

    ``test`` switches the channel off, ``swing`` halves and raises it, and ``both`` does one
    after the other. The error is always 20 % of what the
    channel sells, since the noise of the zones does not depend on the size of the change.
    """
    rng = np.random.default_rng([shop.seed, 7, zlib.crc32(shop.scenario.encode())])
    found = []
    designs = {"test": [(1.0, 0.0)], "swing": [(0.5, 1.5)]}
    designs["both"] = designs["test"] + designs["swing"]
    for truth in shop.channels[:count]:
        spend = float(shop.table[media_column(truth.name, SPEND)].mean())
        sold = steady(shop, {truth.name: spend})
        for before, after in designs[kind]:
            first, last = before * spend, after * spend
            change = steady(shop, {truth.name: last}) - steady(shop, {truth.name: first})
            measured = change + sold * TEST_ERROR * rng.normal()
            found.append(
                ExperimentConfig(
                    channel=truth.name,
                    spend=first,
                    spend_change=last - first,
                    # The engine only admits changes in the direction of the spend.
                    sales_change=max(measured / change, 0.05) * change,
                    sales_error=sold * TEST_ERROR,
                )
            )
    return found


def with_pauses(shop: SyntheticData, weeks: int = 26, block: int = 2) -> SyntheticData:
    """Replace the last half year of spend by levels drawn in advance, whatever the demand."""
    rng = np.random.default_rng([shop.seed, 8])
    table, contributions = shop.table.copy(), shop.contributions.copy()
    roas, marginal = dict(shop.roas), dict(shop.marginal_roas)
    for truth in shop.channels:
        column = media_column(truth.name, SPEND)
        spend = table[column].to_numpy(dtype=float).copy()
        levels = np.repeat(rng.choice([0.2, 1.0, 1.6], weeks // block), block)
        spend[-weeks:] = np.minimum(levels * spend[:-weeks].mean(), shop.max_spend[truth.name])
        top = shop.max_spend[truth.name]
        sales, extra = truth.contribution(spend, top), truth.contribution(spend * 1.01, top)
        table[SALES] += sales - contributions[truth.name]
        contributions[truth.name], table[column] = sales, spend
        roas[truth.name] = float(sales.sum() / spend.sum())
        marginal[truth.name] = float((extra - sales).sum() / (0.01 * spend.sum()))
    return replace(
        shop, table=table, contributions=contributions, roas=roas, marginal_roas=marginal
    )


def with_searches(shop: SyntheticData) -> SyntheticData:
    """Add an index that follows the demand nobody records, with some noise."""
    noise = np.random.default_rng([shop.seed, 9]).normal(size=len(shop.table))
    values = _persistent(len(shop.table), shop.seed) + 0.6 * noise
    controls = [*shop.config.controls, ControlConfig(name="searches")]
    return replace(
        shop,
        table=shop.table.assign(searches=values),
        config=shop.config.model_copy(update={"controls": controls}),
    )


def steady(shop: SyntheticData, plan: dict[str, float]) -> float:
    """True sales per period of a constant plan."""
    total = 0.0
    for t in shop.channels:
        if t.name in plan:
            scaled = np.array([plan[t.name] / shop.max_spend[t.name]])
            total += float(t.effect * hill(scaled, t.kappa, t.slope)[0])
    return total


def judged(plan: Comparison, shop: SyntheticData) -> dict[str, object]:
    """What a plan promises and what it would really sell."""
    before, after = (
        dict(zip(plan.channels["canal"], plan.channels[c], strict=True))
        for c in ("gasto_actual", "gasto_nuevo")
    )
    return {
        "verdict": plan.verdict,
        "gain": plan.gain,
        "real_gain": steady(shop, after) - steady(shop, before),
        "real_sales": steady(shop, before),
        "before": before,
        "after": after,
    }


def ranges(draws: Array, truth: float) -> dict[str, object]:
    """Centre and ranges of one figure next to its truth."""
    return {
        "real": truth,
        "media": float(draws.mean()),
        "mediana": float(np.median(draws)),
        **{str(level): interval(draws, level)[1:] for level in LEVELS},
    }


def run(job: tuple[str, str, int], out: Path) -> None:
    """Fit one shop and write what happened."""
    warnings.filterwarnings("ignore")
    name, scenario, seed = job
    path = out / f"{scenario}-{seed}-{name}.json"
    if path.exists():
        return
    parts, start = name.split("+"), time.time()
    shop = generate(scenario, seed)
    if "pauses" in parts:
        shop = with_pauses(shop)
    if "searches" in parts:
        shop = with_searches(shop)
    config = shop.config.model_copy(update={"shared_demand": "common" in parts})
    for part in parts:
        if part.startswith(("test", "swing", "both")):
            found = with_tests(shop, int(part[-1]), part[:-1])
            config = config.model_copy(update={"experiments": found})
    engine_module.CappedMMM = CappedMMM
    if "moving" in parts:
        engine_module.CappedMMM = partial(
            CappedMMM, time_varying_intercept=moving_baseline(len(shop.table))
        )
    model = PyMCMarketingMMM(config, sampler=SAMPLER).fit(shop.table)
    average, marginal = model.roas_draws()
    budget = float(usual_plan(model).sum())
    held = optimize(model, budget, held=unproven(config))
    rows = [
        {
            "canal": channel,
            "peso_real": float(shop.contributions[channel].sum() / shop.table[SALES].sum()),
            "roas": ranges(average[:, j], shop.roas[channel]),
            "marginal": ranges(marginal[:, j], shop.marginal_roas[channel]),
        }
        for j, channel in enumerate(model.channels)
    ]
    result = {
        "variant": name,
        "scenario": scenario,
        "seed": seed,
        "seconds": round(time.time() - start),
        "quality": model.sampling_quality(),
        "plan": judged(optimize(model, budget), shop),
        "plan_without_more_brand": judged(held, shop),
        "rows": rows,
    }
    path.write_text(json.dumps(result, ensure_ascii=False, indent=1), "utf-8")


if __name__ == "__main__":
    seeds, scenarios, names = STAGES[sys.argv[1]]
    folder = Path(sys.argv[2])
    folder.mkdir(parents=True, exist_ok=True)
    jobs = [(name, scenario, seed) for seed in seeds for scenario in scenarios for name in names]
    with ProcessPoolExecutor(4) as pool:
        list(pool.map(partial(run, out=folder), jobs))
