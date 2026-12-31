"""Whether the reading of new customers is right, on synthetic shops.

Usage: python notebooks/customers_trial.py FOLDER_OF_ADVICE_TRIAL OUTPUT.csv
Uses the fits of all sales made by advice_trial.py.
"""

import sys
from pathlib import Path

import pandas as pd
from advice_trial import SCENARIOS, SEEDS, name

from mmm.evaluation.customers import customers_reading
from mmm.models.pymc_marketing_model import PyMCMarketingMMM
from mmm.synthetic import generate
from mmm.synthetic.customers import NEW_BY_CHANNEL, with_customers

if __name__ == "__main__":
    fits, rows = Path(sys.argv[1]), []
    for seed in SEEDS:
        for scenario in SCENARIOS:
            truth = with_customers(generate(scenario, seed))
            model = PyMCMarketingMMM.load(fits / name(scenario, seed, False))
            found = customers_reading(model, truth.shop.table, truth.shop.config)
            for row in found["channels"]:
                rows.append(
                    {
                        "scenario": scenario,
                        "seed": seed,
                        "share": found["new_share"],
                        "roas_real": truth.roas[row["canal"]],
                        "parte_real": NEW_BY_CHANNEL[row["canal"]],
                        **row,
                    }
                )
    table = pd.DataFrame(rows)
    table.to_csv(sys.argv[2], index=False)
    table["inside"] = table["parte_real"].between(
        table["parte_nuevos_minimo"], table["parte_nuevos_maximo"]
    )
    table["roas_inside"] = table["roas_real"].between(table["roas_minimo"], table["roas_maximo"])
    table["truth"] = (table["parte_real"] > table["share"]).map(
        {True: "mas_nuevos", False: "menos_nuevos"}
    )
    columns = ["parte_real", "parte_nuevos", "parte_nuevos_minimo", "parte_nuevos_maximo"]
    columns += ["inside", "roas_real", "roas", "roas_inside"]
    print(table.groupby("canal")[columns].mean().round(2).to_string())
    print(table.groupby(["resultado", "truth"]).size())
    print(table.groupby(["canal", "resultado"]).size().unstack(fill_value=0))
