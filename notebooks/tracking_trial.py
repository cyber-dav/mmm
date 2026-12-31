"""How often the follow-up of a plan gives a false alarm, in shops where nothing went wrong.

    python notebooks/tracking_trial.py OUT.csv

Each synthetic shop is fitted without its last weeks. Its spend in them is taken as the plan, so
sales should be inside what was expected in nine of every ten shops.
"""

import sys
from concurrent.futures import ProcessPoolExecutor

import pandas as pd

from mmm.models.pymc_marketing_model import PyMCMarketingMMM, SamplerSettings
from mmm.optimization.budget import usual_plan
from mmm.optimization.tracking import progress
from mmm.synthetic import generate

WEEKS = 6
SAMPLER = SamplerSettings(chains=2, cores=1, draws=250, tune=500, target_accept=0.9)
SHOPS = [
    (scenario, seed)
    for scenario in ("base", "two_years", "hidden_demand")
    for seed in range(201, 205)
]


def run(shop: tuple[str, int]) -> list[dict[str, object]]:
    """Follow the last weeks of a shop from two different dates."""
    data = generate(*shop)
    out = []
    for gap in (0, 20):
        table = data.table.iloc[: len(data.table) - gap].reset_index(drop=True)
        known = table.iloc[:-WEEKS]
        model = PyMCMarketingMMM(data.config, sampler=SAMPLER).fit(known)
        last = known["fecha"].max()
        later = table.iloc[-WEEKS:]
        plan = {name: float(later[f"{name}_gasto"].mean()) for name in model.channels}
        usual = dict(usual_plan(model))
        found = progress(model, table, last, last + pd.Timedelta(days=1), plan, usual)
        assert found.total is not None
        inside = [
            low <= x <= high for x, (low, high) in zip(found.sales, found.expected, strict=True)
        ]
        out.append(
            {"scenario": shop[0], "seed": shop[1], "gap": gap, "state": found.state}
            | {"sales": sum(found.sales), "low": found.total[0], "high": found.total[1]}
            | {"weeks_inside": sum(inside)}
        )
    return out


if __name__ == "__main__":
    with ProcessPoolExecutor(4) as pool:
        rows = [row for part in pool.map(run, SHOPS) for row in part]
    table = pd.DataFrame(rows)
    table.to_csv(sys.argv[1], index=False)
    print(table.to_string())
