"""Whether measuring the weeks around a promotion helps, and what it costs if there are no dips.

Usage: python notebooks/promotions_trial.py OUTPUT_FOLDER [FIRST_SEED]
The first version was judged with seeds 601-603 and the final one with 621-623.
"""

import json
import sys
import warnings
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from advice_trial import SAMPLER

from mmm.evaluation.metrics import wmape
from mmm.evaluation.promotions import promotion_effects
from mmm.ingest.schema import SALES
from mmm.models.pymc_marketing_model import PyMCMarketingMMM
from mmm.synthetic import generate
from mmm.synthetic.promotions import PROMOTIONS, REST, WAIT, with_dips

SCENARIOS = ("base", "demand_driven", "hidden_demand")
WAYS: dict[str, list[str]] = {
    "plain": [],
    "promo": ["promocion"],
    "both": list(PROMOTIONS),
}
UNSEEN = 13


def one(job: tuple[Path, str, int, bool, str]) -> None:
    """Fit all but the last quarter and compare with the truth."""
    output, scenario, seed, dips, way = job
    target = output / f"{scenario}-{seed}-{'dips' if dips else 'nodips'}-{way}.json"
    if target.is_file():
        return
    warnings.filterwarnings("ignore")
    shop = generate(scenario, seed)
    shop = with_dips(shop) if dips else shop
    config = shop.config.model_copy(update={"dips": WAYS[way]})
    train, future = shop.table.iloc[:-UNSEEN], shop.table.iloc[-UNSEEN:]
    model = PyMCMarketingMMM(config, sampler=SAMPLER).fit(train)
    predicted = model.predict(future)
    net = 1 - WAIT - sum(REST) if dips else 1.0
    extra = {n: float(shop.contributions[n].iloc[:-UNSEEN].max()) for n in PROMOTIONS}
    draws = model.control_draws()
    roas = model.roas()
    roas["real"] = roas["canal"].map(
        {
            c.name: float(
                shop.contributions[c.name].iloc[:-UNSEEN].sum() / train[f"{c.name}_gasto"].sum()
            )
            for c in shop.channels
        }
    )
    target.write_text(
        json.dumps(
            {
                "wmape": wmape(future[SALES].to_numpy(), predicted["media"].to_numpy()),
                "during": {n: float(draws[n].mean()) for n in PROMOTIONS if n in draws},
                "effects": promotion_effects(model).to_dict("records"),
                "true_during": extra,
                "true_net": {n: v * net for n, v in extra.items()},
                "roas": roas.to_dict("records"),
                "quality": model.sampling_quality(),
            }
        )
    )
    print(target.stem, flush=True)


if __name__ == "__main__":
    output = Path(sys.argv[1])
    output.mkdir(parents=True, exist_ok=True)
    first = int(sys.argv[2]) if len(sys.argv) > 2 else 601
    jobs = [
        (output, scenario, seed, dips, way)
        for seed in range(first, first + 3)
        for scenario in SCENARIOS
        for dips in (True, False)
        for way in WAYS
    ]
    with ProcessPoolExecutor(4) as pool:
        list(pool.map(one, jobs))
