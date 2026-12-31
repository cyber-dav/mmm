"""Whether the reading of new customers is right, on synthetic shops.

Usage: python notebooks/customers_trial.py FOLDER_OF_ADVICE_TRIAL OUTPUT_FOLDER
Reuses the fits of all sales made by advice_trial.py.
"""

import json
import sys
import warnings
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from advice_trial import SAMPLER, SCENARIOS, SEEDS, name

from mmm.evaluation.customers import customers_config, customers_reading, customers_table
from mmm.models.pymc_marketing_model import PyMCMarketingMMM
from mmm.synthetic import generate
from mmm.synthetic.customers import NEW_BY_CHANNEL, with_customers


def one(job: tuple[Path, Path, str, int]) -> None:
    """Fit sales to new customers and compare the reading with the truth."""
    fits, output, scenario, seed = job
    target = output / f"{scenario}-{seed}.json"
    if target.is_file():
        return
    warnings.filterwarnings("ignore")
    truth = with_customers(generate(scenario, seed))
    config, table = truth.shop.config, truth.shop.table
    main = PyMCMarketingMMM.load(fits / name(scenario, seed, False))
    second = PyMCMarketingMMM(customers_config(config), sampler=SAMPLER)
    second.fit(customers_table(table))
    found = customers_reading(second, main, table, config)
    for row in found["channels"]:
        row["real"] = truth.roas[row["canal"]]
        row["parte_real"] = NEW_BY_CHANNEL[row["canal"]]
    target.write_text(json.dumps(found, default=float))
    print(target.stem, flush=True)


if __name__ == "__main__":
    fits, output = Path(sys.argv[1]), Path(sys.argv[2])
    output.mkdir(parents=True, exist_ok=True)
    jobs = [(fits, output, scenario, seed) for seed in SEEDS for scenario in SCENARIOS]
    with ProcessPoolExecutor(4) as pool:
        list(pool.map(one, jobs))
